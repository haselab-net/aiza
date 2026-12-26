/* aiza-box-door -- the way into the Email box's 会話だけ (2026-12-26):
 *
 *   podman exec -i <box> aiza-box-door python3 -I aiza-box-chat -- claude ... -p ...
 *
 * The relay aiza-box-chat closes its /proc entry itself (PR_SET_DUMPABLE), but python takes a moment to get
 * there, and a process of the same uid waiting for it could open the relay's input and output pipes again
 * through /proc/<relay>/fd in that moment, and keep them. A file its caller cannot read is run with that entry
 * closed from the exec on; the kernel does so only for a program, not for a script. So this program, installed
 * so that the box's user can run it and not read it (root's, 0711), holds the three pipes from outside, and gives
 * the command three sockets instead: a socket cannot be opened again through /proc, whoever looks.
 * It copies bytes and knows nothing of them. It has no rights of its own (never setuid).
 *
 * Build: gcc -O2 -static -Wall -Wextra -Werror -o aiza-box-door aiza-box-door.c
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/signalfd.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>

#define PIECE 4096      /* poll says a pipe takes this much without waiting (PIPE_BUF) */

struct flow {
    int from, to;
    int ended;          /* nothing more comes from `from` */
    int deaf;           /* `to` takes no more: what comes is read and dropped */
    size_t at, len;
    char buf[1 << 16];
};

static struct flow in, out, err;

static void say(const char *s)
{
    ssize_t n = write(2, s, strlen(s));
    (void)n;
}

static void fill(struct flow *f)
{
    ssize_t n = read(f->from, f->buf, sizeof f->buf);
    if (n > 0) {
        f->at = 0;
        f->len = f->deaf ? 0 : (size_t)n;
    } else if (n == 0 || (errno != EINTR && errno != EAGAIN)) {
        f->ended = 1;
    }
}

static void empty(struct flow *f, int is_socket)
{
    size_t left = f->len - f->at;
    ssize_t n = is_socket ? send(f->to, f->buf + f->at, left, MSG_DONTWAIT | MSG_NOSIGNAL)
                          : write(f->to, f->buf + f->at, left < PIECE ? left : PIECE);
    if (n >= 0) {
        f->at += (size_t)n;
    } else if (errno != EINTR && errno != EAGAIN) {
        f->deaf = 1;
        f->at = f->len;
    }
    if (f->at == f->len)
        f->at = f->len = 0;
}

int main(int argc, char **argv)
{
    int i[2], o[2], e[2], fd, status = 0, gone = 0, told = 0;
    sigset_t ours, before;
    pid_t child;

    if (argc < 2) {
        say("aiza-box-door: usage: aiza-box-door COMMAND ...\n");
        return 2;
    }
    for (fd = 0; fd < 3; fd++)
        if (fcntl(fd, F_GETFD) < 0)
            return 2;
    if (prctl(PR_GET_DUMPABLE, 0, 0, 0, 0) == 1) {      /* installed readable: it would guard nothing */
        say("aiza-box-door: this file can be read by its caller; not started\n");
        return 2;
    }
    sigemptyset(&ours);
    sigaddset(&ours, SIGTERM);
    sigaddset(&ours, SIGHUP);
    sigaddset(&ours, SIGINT);
    sigaddset(&ours, SIGCHLD);
    if (sigprocmask(SIG_BLOCK, &ours, &before) < 0
        || socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, i) < 0
        || socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, o) < 0
        || socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, e) < 0
        || (fd = signalfd(-1, &ours, SFD_CLOEXEC | SFD_NONBLOCK)) < 0
        || (child = fork()) < 0) {
        say("aiza-box-door: could not start\n");
        return 2;
    }
    if (child == 0) {
        /* the pipes are gone from here before the exec makes this process one that can be looked into */
        if (dup2(i[1], 0) < 0 || dup2(o[1], 1) < 0 || dup2(e[1], 2) < 0
            || sigprocmask(SIG_SETMASK, &before, NULL) < 0)
            _exit(126);
        execvp(argv[1], argv + 1);
        say("aiza-box-door: could not run the command\n");
        _exit(127);
    }
    close(i[1]);
    close(o[1]);
    close(e[1]);
    signal(SIGPIPE, SIG_IGN);
    in.from = 0, in.to = i[0];
    out.from = o[0], out.to = 1;
    err.from = e[0], err.to = 2;

    for (;;) {
        struct flow *f[3] = {&in, &out, &err};
        struct pollfd p[4];
        int k, n, waiting = 0;

        if (in.ended && !in.len && !told) {     /* the input from outside is over: so is the command's */
            shutdown(in.to, SHUT_WR);
            told = 1;
        }
        if (gone && out.ended && err.ended && !out.len && !err.len)
            break;
        for (k = 0; k < 3; k++) {
            p[k].fd = -1;
            p[k].events = p[k].revents = 0;
            if (f[k]->len) {
                p[k].fd = f[k]->to;
                p[k].events = POLLOUT;
                waiting |= k > 0;
            } else if (!f[k]->ended) {
                p[k].fd = f[k]->from;
                p[k].events = POLLIN;
            }
        }
        p[3].fd = fd;
        p[3].events = POLLIN;
        p[3].revents = 0;
        /* the command is gone and something it left holds its output: a second more, no longer */
        n = poll(p, 4, gone && !waiting ? 1000 : -1);
        if (n == 0)
            break;
        if (n < 0) {
            if (errno == EINTR)
                continue;
            kill(child, SIGTERM);
            return 2;
        }
        if (p[3].revents) {
            struct signalfd_siginfo s;
            while (read(fd, &s, sizeof s) == (ssize_t)sizeof s)
                if (s.ssi_signo != SIGCHLD && !gone)
                    kill(child, SIGTERM);
            if (!gone && waitpid(child, &status, WNOHANG) == child) {
                gone = 1;
                in.ended = 1;
                in.len = 0;
            }
        }
        for (k = 0; k < 3; k++) {
            if (!p[k].revents)
                continue;
            if (f[k]->len)
                empty(f[k], k == 0);
            else if (!f[k]->ended)
                fill(f[k]);
        }
    }
    return WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
}
