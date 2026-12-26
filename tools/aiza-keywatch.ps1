# aiza-keywatch -- on a "keyshare" Windows machine (the deployment notes), as
# SYSTEM (Scheduled Task "aiza-keywatch", installed by root through aiops):
# which process opened an AI-za user's Claude key on the host's share, and
# which process opened a claude.exe for reading its memory. A real-time ETW
# session, no driver and nothing to download:
#   - Microsoft-Windows-Kernel-File, Create (event 12): every open, also of a
#     file on the SMB redirector (\Device\Mup\127.0.0.1\aizakey-<user>\...);
#     kept only for ...\aizakey-*\...\.credentials.json.
#   - Microsoft-Windows-Kernel-Audit-API-Calls, PsOpenProcess (event 5): kept
#     only when the target is a claude.exe and the access includes
#     PROCESS_VM_READ/VM_WRITE (0x10/0x20), and the caller is another process.
# Writes one JSON line per event to C:\ProgramData\aiza-keywatch\events.jsonl
# (time, kind, process id, image, ancestors' ids and images, path or
# target), plus "alive" every 60 s with how far the trace is behind (seconds
# since the last event was taken up; a running Windows opens files all the
# time) and how many events Windows had to drop. Every record is numbered ("n");
# repeats are written as one with their "count". A memory event also carries "exe": what the
# opener's own program file is (Exe below) -- its path, who signed it, whether
# only the system and administrators can change it. These are facts only; the
# backend decides which products pass. Never reads a file's contents. The AI-za
# backend of each user reads the lines for its own share and decides what is
# not its own Claude (aiza-backend's _keys_watch). The shared account is an
# administrator (the user's decision), so it can stop this: a missing "alive"
# is shown as "no watch" -- the record that cannot be erased is the host's.
param([int]$Seconds = 0, [string]$Dir = '')
$ErrorActionPreference = 'Stop'
$dir = if ($Dir) { $Dir } else { Join-Path $env:ProgramData 'aiza-keywatch' }
New-Item -ItemType Directory -Force $dir | Out-Null
Add-Type -TypeDefinition @"
using System; using System.IO; using System.Text; using System.Threading;
using System.Collections.Generic; using System.Diagnostics; using System.Runtime.InteropServices;
using System.Text.RegularExpressions; using System.Security.AccessControl; using System.Security.Principal;
public static class AizaKeyWatch {
  const string Session = "aiza-keywatch";
  static readonly Guid KernelFile = new Guid("edd08927-9cc4-4e65-b970-c2560fb5c289");
  static readonly Guid AuditApi = new Guid("e02a841c-75a3-4fa7-afc8-ae09cf9b7f23");
  static readonly Guid KernelProcess = new Guid("22fb2cd6-0e7b-422b-a0c7-2fad1fd0e716");
  // pid -> parent and image, from process starts (and a snapshot at start): a
  // process that opened the key may have exited by the time its event comes.
  static Dictionary<int,int> parentOf = new Dictionary<int,int>();
  static Dictionary<int,string> imageOf = new Dictionary<int,string>();
  [DllImport("advapi32.dll", CharSet=CharSet.Unicode)] static extern int StartTraceW(out ulong h, string name, IntPtr props);
  [DllImport("advapi32.dll", CharSet=CharSet.Unicode)] static extern int ControlTraceW(ulong h, string name, IntPtr props, uint code);
  [DllImport("advapi32.dll")] static extern int EnableTraceEx2(ulong h, ref Guid p, uint ctl, byte level, ulong any, ulong all, uint timeout, IntPtr param);
  [DllImport("advapi32.dll")] static extern ulong OpenTraceW(IntPtr logfile);
  [DllImport("advapi32.dll")] static extern int ProcessTrace(ulong[] h, uint n, IntPtr s, IntPtr e);
  [DllImport("kernel32.dll")] static extern IntPtr OpenProcess(uint a, bool i, int pid);
  [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
  [DllImport("kernel32.dll", CharSet=CharSet.Unicode)] static extern bool QueryFullProcessImageNameW(IntPtr h, int f, StringBuilder s, ref int n);
  [DllImport("kernel32.dll")] static extern IntPtr CreateToolhelp32Snapshot(uint f, uint pid);
  [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)] struct PE32 { public uint dwSize, cntUsage, th32ProcessID; public IntPtr th32DefaultHeapID; public uint th32ModuleID, cntThreads, th32ParentProcessID; public int pcPriClassBase; public uint dwFlags; [MarshalAs(UnmanagedType.ByValTStr, SizeConst=260)] public string szExeFile; }
  [DllImport("kernel32.dll", CharSet=CharSet.Unicode)] static extern bool Process32FirstW(IntPtr s, ref PE32 e);
  [DllImport("kernel32.dll", CharSet=CharSet.Unicode)] static extern bool Process32NextW(IntPtr s, ref PE32 e);
  delegate void Callback(IntPtr rec);
  static Callback keep;
  static StreamWriter log; static string logPath; static readonly object lk = new object();
  static HashSet<int> claude = new HashSet<int>(); static DateTime claudeAt = DateTime.MinValue;

  // ---- the opener's program file ----
  [DllImport("kernel32.dll")] static extern bool GetProcessTimes(IntPtr h, out long created, out long exited, out long kernel, out long user);
  [DllImport("kernel32.dll", CharSet=CharSet.Unicode)] static extern uint GetFinalPathNameByHandleW(IntPtr h, StringBuilder s, uint n, uint flags);
  [DllImport("wintrust.dll")] static extern int WinVerifyTrust(IntPtr hwnd, ref Guid action, IntPtr data);
  [DllImport("wintrust.dll")] static extern IntPtr WTHelperProvDataFromStateData(IntPtr state);
  [DllImport("wintrust.dll")] static extern IntPtr WTHelperGetProvSignerFromChain(IntPtr prov, uint signer, bool counter, uint n);
  [DllImport("crypt32.dll", CharSet=CharSet.Unicode)] static extern uint CertGetNameStringW(IntPtr cert, uint type, uint flags, [MarshalAs(UnmanagedType.LPStr)] string oid, StringBuilder s, uint n);
  class ExeFacts { public string Org = ""; public bool Locked; public long Size, Written; public DateTime At; }
  static Dictionary<string,ExeFacts> exes = new Dictionary<string,ExeFacts>();   // locked: one Look at a time writes it, the trace's thread reads it
  static int looking;                  // 1 while a Look runs: never a second one beside it
  static long lastEvent = DateTime.UtcNow.Ticks; static ulong session;

  // The only files that are opened: the backend's KEYS_MEM_PRODUCTS. Anyone may
  // write in Steam's folder (the backend only tells of it).
  const string Steam = "c:\\program files (x86)\\steam\\steam.exe";
  static bool KnownPlace(string key) {
    return SystemPlace(key) || key == Steam || key == "c:\\program files (x86)\\microsoft\\edge\\application\\msedge.exe"
      || (key.StartsWith("c:\\program files\\google\\drive file stream\\", StringComparison.Ordinal) && key.EndsWith("\\googledrivefs.exe", StringComparison.Ordinal));
  }
  // Windows' own places, by the folder itself (not what is below it): the backend's KEYS_SYSTEM_PLACES.
  static bool SystemPlace(string key) {
    string d = Path.GetDirectoryName(key) + "\\";
    return d == "c:\\windows\\system32\\" || d == "c:\\windows\\system32\\wbem\\"
      || d == "c:\\windows\\syswow64\\" || d == "c:\\windows\\syswow64\\wbem\\" || d == "c:\\program files\\windows defender\\"
      || d.StartsWith("c:\\programdata\\microsoft\\windows defender\\platform\\", StringComparison.Ordinal);
  }
  // The organization (O=) in the certificate of the file's own Authenticode
  // signature when Windows trusts it, else "". No network: neither revocation
  // nor a missing certificate is fetched (this runs on the trace's thread).
  static string Signer(string path, IntPtr file) {
    if (IntPtr.Size != 8) return "";                 // the offsets below are x64's
    Guid verify = new Guid("00AAC56B-CD44-11d0-8CC2-00C04FC295EE");   // WINTRUST_ACTION_GENERIC_VERIFY_V2
    IntPtr name = Marshal.StringToHGlobalUni(path), fi = Marshal.AllocHGlobal(32), wd = Marshal.AllocHGlobal(88);
    try {
      for (int i = 0; i < 32; i++) Marshal.WriteByte(fi, i, 0);
      for (int i = 0; i < 88; i++) Marshal.WriteByte(wd, i, 0);
      Marshal.WriteInt32(fi, 0, 32); Marshal.WriteIntPtr(fi, 8, name); Marshal.WriteIntPtr(fi, 16, file);   // WINTRUST_FILE_INFO
      Marshal.WriteInt32(wd, 0, 88);                 // WINTRUST_DATA.cbStruct
      Marshal.WriteInt32(wd, 24, 2);                 // dwUIChoice = WTD_UI_NONE
      Marshal.WriteInt32(wd, 32, 1);                 // dwUnionChoice = WTD_CHOICE_FILE
      Marshal.WriteIntPtr(wd, 40, fi);
      Marshal.WriteInt32(wd, 48, 1);                 // dwStateAction = WTD_STATEACTION_VERIFY
      Marshal.WriteInt32(wd, 72, 0x1010);            // WTD_CACHE_ONLY_URL_RETRIEVAL | WTD_REVOCATION_CHECK_NONE
      string org = "";
      try {
        if (WinVerifyTrust(new IntPtr(-1), ref verify, wd) == 0) {
          IntPtr prov = WTHelperProvDataFromStateData(Marshal.ReadIntPtr(wd, 56));
          IntPtr sg = prov == IntPtr.Zero ? IntPtr.Zero : WTHelperGetProvSignerFromChain(prov, 0, false, 0);
          if (sg != IntPtr.Zero && Marshal.ReadInt32(sg, 12) > 0) {     // CRYPT_PROVIDER_SGNR.csCertChain
            IntPtr cert = Marshal.ReadIntPtr(Marshal.ReadIntPtr(sg, 16), 8);   // pasCertChain[0].pCert, the signer's own
            var sb = new StringBuilder(256);
            if (cert != IntPtr.Zero && CertGetNameStringW(cert, 3, 0, "2.5.4.10", sb, 256) > 1) org = sb.ToString();
          }
        }
      } finally { Marshal.WriteInt32(wd, 48, 2); WinVerifyTrust(new IntPtr(-1), ref verify, wd); }   // WTD_STATEACTION_CLOSE
      return org;
    } finally { Marshal.FreeHGlobal(wd); Marshal.FreeHGlobal(fi); Marshal.FreeHGlobal(name); }
  }
  static bool Trusted(SecurityIdentifier s) {
    return s != null && (s.Value == "S-1-5-18" || s.Value == "S-1-5-32-544"      // SYSTEM, Administrators, TrustedInstaller
      || s.Value == "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464");
  }
  // Nobody but those three owns it or is given any of these rights on it.
  static bool Held(FileSystemSecurity sec, uint rights) {
    var sd = new RawSecurityDescriptor(sec.GetSecurityDescriptorBinaryForm(), 0);
    if (!Trusted(sd.Owner) || sd.DiscretionaryAcl == null) return false;
    foreach (GenericAce a in sd.DiscretionaryAcl) {
      if ((a.AceFlags & AceFlags.InheritOnly) != 0) continue;
      var q = a as QualifiedAce; if (q == null) return false;
      if (q.AceQualifier == AceQualifier.AccessDenied) continue;
      if (q.AceQualifier != AceQualifier.AccessAllowed) return false;
      if (((uint)q.AccessMask & rights) != 0 && !Trusted(q.SecurityIdentifier)) return false;
    }
    return true;
  }
  static bool Locked(string path) {
    const AccessControlSections S = AccessControlSections.Access | AccessControlSections.Owner;
    const uint Replace = 0x500D0040, Write = Replace | 0x16;   // delete (also a child), take over, generic write/all; + write, add, extended attributes
    if (!Held(new FileSecurity(path, S), Write)) return false;
    string d = Path.GetDirectoryName(path);
    if (!Held(new DirectorySecurity(d, S), Write)) return false;         // a DLL beside it would be loaded into it
    while ((d = Path.GetDirectoryName(d)) != null) if (!Held(new DirectorySecurity(d, S), Replace)) return false;
    return true;
  }
  // Opens the file and finds out who signed it and who can change it; null when it cannot be told.
  static ExeFacts Look(string path) {
    ExeFacts x; string key = path.ToLowerInvariant();
    if (new DriveInfo(path.Substring(0, 1)).DriveType != DriveType.Fixed) return null;
    using (var f = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read)) {
      IntPtr fh = f.SafeFileHandle.DangerousGetHandle();
      var fin = new StringBuilder(1024); uint m = GetFinalPathNameByHandleW(fh, fin, 1024, 0);
      // The name is the running program's; what it opens now must be that very
      // place, not one that a link put there since leads to.
      if (m == 0 || m >= 1024 || !string.Equals(fin.ToString(), "\\\\?\\" + path, StringComparison.OrdinalIgnoreCase)) return null;
      long size = f.Length, written = File.GetLastWriteTimeUtc(path).Ticks;
      if (!exes.TryGetValue(key, out x) || x.Size != size || x.Written != written || (DateTime.UtcNow - x.At).TotalSeconds > (x.Locked ? 600 : 5)) {
        x = new ExeFacts { Size = size, Written = written, At = DateTime.UtcNow, Locked = Locked(path) };
        // The whole file is read for it: where anyone can write, not a huge one, and not remembered for long.
        // Windows' own are signed in a catalog, not in the file: their place is what counts.
        if ((x.Locked && !SystemPlace(key)) || (key == Steam && size <= 32L << 20)) x.Org = Signer(path, fh);
        lock (exes) { if (exes.Count > 500) exes.Clear(); exes[key] = x; }
      }
      return x;
    }
  }
  // The trace's thread waits for a Look 2 s at most: opening a file can be held
  // up by whoever holds it, and the events behind this one must be written. One
  // that hangs stays the only one; until it ends nothing is found out.
  static long waited, waitedSince;     // on the trace's thread only
  static ExeFacts LookSoon(string path) {
    // where nobody else can write, what was found stays true for a while (Defender opens every process, often)
    ExeFacts known; string key = path.ToLowerInvariant();
    lock (exes) { if (exes.TryGetValue(key, out known) && known.Locked && (DateTime.UtcNow - known.At).TotalSeconds <= 600) return known; }
    // all the waits together: 5 s in 10 minutes, then nothing is looked at until those are over
    long now = DateTime.UtcNow.Ticks;
    if (now - waitedSince > 10 * TimeSpan.TicksPerMinute || now < waitedSince) { waitedSince = now; waited = 0; }
    if (waited >= 5 * TimeSpan.TicksPerSecond) return null;
    if (Interlocked.CompareExchange(ref looking, 1, 0) != 0) return null;
    ExeFacts found = null; var done = new ManualResetEvent(false);
    try {
      new Thread(() => {
        try { found = Look(path); } catch (Exception) { }
        finally { Interlocked.Exchange(ref looking, 0); done.Set(); }
      }) { IsBackground = true }.Start();
    } catch (Exception) { Interlocked.Exchange(ref looking, 0); return null; }
    var clock = Stopwatch.StartNew(); bool ended = done.WaitOne(2000);
    waited += clock.Elapsed.Ticks;
    return ended ? found : null;
  }
  // ,"exe":{...} for the process that opened, or "" when it cannot be told: its
  // path alone unless it runs from a KnownPlace.
  static string Exe(int pid, long at) {
    IntPtr h = OpenProcess(0x1000, false, pid); if (h == IntPtr.Zero) return "";
    try {
      // the number may be another process's by now: it must have been there at the event's time
      long made, t2, t3, t4; if (!GetProcessTimes(h, out made, out t2, out t3, out t4) || made > at) return "";
      var sb = new StringBuilder(1024); int n = sb.Capacity;
      if (!QueryFullProcessImageNameW(h, 0, sb, ref n)) return "";
      string path = sb.ToString(), rest = "";
      if (KnownPlace(path.ToLowerInvariant())) {
        ExeFacts x = LookSoon(path); if (x == null) return "";
        rest = ",\"org\":\"" + J(x.Org) + "\",\"locked\":" + (x.Locked ? "true" : "false");
      }
      return ",\"exe\":{\"path\":\"" + J(path) + "\"" + rest + "}";
    } catch (Exception) { return ""; } finally { CloseHandle(h); }
  }

  static IntPtr Props() {
    int size = 120 + 2048; IntPtr p = Marshal.AllocHGlobal(size);
    for (int i = 0; i < size; i++) Marshal.WriteByte(p, i, 0);
    Marshal.WriteInt32(p, 0, size);                // Wnode.BufferSize
    Marshal.WriteInt32(p, 44, 0x00020000);         // Wnode.Flags = WNODE_FLAG_TRACED_GUID
    Marshal.WriteInt32(p, 40, 1);                  // Wnode.ClientContext = QPC
    Marshal.WriteInt32(p, 48, 64);                 // BufferSize (KB)
    Marshal.WriteInt32(p, 64, 0x00000100);         // LogFileMode = EVENT_TRACE_REAL_TIME_MODE
    Marshal.WriteInt32(p, 68, 1);                  // FlushTimer (s)
    Marshal.WriteInt32(p, 116, 120);               // LoggerNameOffset
    return p;
  }
  static string Img(int pid) {
    lock (lk) { if (imageOf.ContainsKey(pid)) return imageOf[pid]; }
    IntPtr h = OpenProcess(0x1000, false, pid); if (h == IntPtr.Zero) return "?";
    var sb = new StringBuilder(1024); int n = sb.Capacity;
    string r = QueryFullProcessImageNameW(h, 0, sb, ref n) ? sb.ToString() : "?"; CloseHandle(h); return r;
  }
  static void Snapshot() {
    IntPtr s = CreateToolhelp32Snapshot(2, 0); var e = new PE32(); e.dwSize = (uint)Marshal.SizeOf(typeof(PE32));
    lock (lk) {
      if (Process32FirstW(s, ref e)) do {
        int id = (int)e.th32ProcessID;
        if (!parentOf.ContainsKey(id)) { parentOf[id] = (int)e.th32ParentProcessID; imageOf[id] = e.szExeFile; }
      } while (Process32NextW(s, ref e));
    }
    CloseHandle(s);
  }
  static string Chain(int pid) {          // [[pid,"image"],...] up to 8 ancestors
    Dictionary<int,int> parent; Dictionary<int,string> name;
    lock (lk) { parent = new Dictionary<int,int>(parentOf); name = new Dictionary<int,string>(imageOf); }
    var sb = new StringBuilder("["); int p = pid;
    for (int i = 0; i < 8 && parent.ContainsKey(p); i++) {
      int q = parent[p]; if (q == 0 || q == p) break;
      if (sb.Length > 1) sb.Append(',');
      sb.Append("[").Append(q).Append(",\"").Append(J(name.ContainsKey(q) ? name[q] : "?")).Append("\"]"); p = q;
    }
    return sb.Append("]").ToString();
  }
  static string J(string s) {             // one record is one line: whatever a reader may take for a line's end is escaped
    var sb = new StringBuilder(s.Length + 8);
    foreach (char c in s) {
      if (c == '\\' || c == '"') sb.Append('\\').Append(c);
      else if (c < 0x20 || (c >= 0x7f && c <= 0x9f) || c == 0x2028 || c == 0x2029) sb.Append("\\u").Append(((int)c).ToString("x4"));
      else sb.Append(c);
    }
    return sb.ToString();
  }
  // Every record has a number, one more than the one before it, also over a new
  // log and a new start of the watch: the backend sees by it when it missed any.
  static long number;
  static long LastNumber(string path) {
    long n = 0;
    foreach (string p in new string[] { path + ".1", path }) try {
      using (var f = new FileStream(p, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete)) {
        f.Seek(Math.Max(0, f.Length - 262144), SeekOrigin.Begin);
        foreach (string line in new StreamReader(f, new UTF8Encoding(false)).ReadToEnd().Split('\n')) {
          Match m = Regex.Match(line, "^\\{\"t\":\"[^\"]*\",\"n\":([0-9]{1,18}),");   // a quote inside a name is escaped, so only our own field fits
          if (m.Success) n = Math.Max(n, long.Parse(m.Groups[1].Value));
        }
      }
    } catch (IOException) { }
    return n;
  }
  static bool EndsLine(string path) {
    using (var f = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete)) { f.Seek(-1, SeekOrigin.End); return f.ReadByte() == '\n'; }
  }
  // Repeats: the same process opening the same thing in the same way is written
  // at once the first time, then once in that many seconds with how many there were. A
  // process that still makes more than FloodAt records of one sort in a minute
  // (memory, a key's file, another path) is written as "flood" -- to the backend
  // an unknown process, and records missing -- and no more of that sort that minute.
  // Used on the trace's thread only.
  class Repeat { public long At; public int Count; }
  static Dictionary<string,Repeat> repeats = new Dictionary<string,Repeat>();
  static Dictionary<int,long> startedAt = new Dictionary<int,long>();   // a process number used again is another process
  static Dictionary<string,int> minute = new Dictionary<string,int>(); static long minuteAt; static int mem2s;
  const int FloodAt = 300, Mem2At = 60;
  static string Who(int pid) { long s; return pid + "@" + (startedAt.TryGetValue(pid, out s) ? s : 0); }
  static void WriteOnce(string kind, string sort, int pid, string what, int seconds, long at, Func<string> rest) {
    string who = Who(pid), key = kind + "|" + who + "|" + what; Repeat x;
    if (repeats.TryGetValue(key, out x) && at - x.At < seconds * TimeSpan.TicksPerSecond && at >= x.At) { if (x.Count < int.MaxValue) x.Count++; return; }
    int count = x == null ? 1 : x.Count + 1;
    if (at - minuteAt >= TimeSpan.TicksPerMinute || at < minuteAt) { minuteAt = at; minute.Clear(); mem2s = 0; }
    if (kind == "mem2") { if (++mem2s > Mem2At) return; }               // only measured: no more than this a minute
    else {
      int m; minute.TryGetValue(sort + who, out m); minute[sort + who] = m + 1;
      if (m == FloodAt) Write("flood", ",\"of\":\"" + kind + "\",\"pid\":" + pid + ",\"img\":\"" + J(Img(pid)) + "\",\"chain\":" + Chain(pid));
      if (m >= FloodAt) return;
    }
    if (repeats.Count > 20000) repeats.Clear();
    repeats[key] = new Repeat { At = at };
    Write(kind, ",\"pid\":" + pid + ",\"img\":\"" + J(Img(pid)) + "\",\"chain\":" + Chain(pid) + rest() + (count > 1 ? ",\"count\":" + count : ""));
  }
  public static void Write(string kind, string rest) {
    lock (lk) {
      if (log.BaseStream.Length > 20L << 20) { log.Close(); File.Copy(logPath, logPath + ".1", true); log = new StreamWriter(logPath, false, new UTF8Encoding(false)); log.AutoFlush = true; }
      log.WriteLine("{\"t\":\"" + DateTime.UtcNow.ToString("o") + "\",\"n\":" + (++number) + ",\"k\":\"" + kind + "\"" + rest + "}");
    }
  }
  static bool IsClaude(int pid) {
    if ((DateTime.UtcNow - claudeAt).TotalSeconds > 3) {
      var s = new HashSet<int>(); foreach (var p in Process.GetProcessesByName("claude")) s.Add(p.Id);
      claude = s; claudeAt = DateTime.UtcNow;
    }
    return claude.Contains(pid);
  }
  // For "alive": seconds since the time of the last event taken up, and the session's dropped events and buffers.
  static string Pace() {
    long behind = (DateTime.UtcNow.Ticks - Interlocked.Read(ref lastEvent)) / TimeSpan.TicksPerSecond; int lost = -1;
    IntPtr p = Props();
    if (ControlTraceW(session, null, p, 0) == 0) lost = Marshal.ReadInt32(p, 88) + Marshal.ReadInt32(p, 100);   // QUERY: EventsLost, RealTimeBuffersLost
    Marshal.FreeHGlobal(p);
    return ",\"behind\":" + Math.Max(0, behind) + (lost < 0 ? "" : ",\"lost\":" + lost);
  }
  static void OnEvent(IntPtr r) {
    try {
      long at = Marshal.ReadInt64(r, 16);            // the record's time, a FILETIME
      Interlocked.Exchange(ref lastEvent, DateTime.FromFileTimeUtc(at).Ticks);
      Guid prov = (Guid)Marshal.PtrToStructure(new IntPtr(r.ToInt64() + 24), typeof(Guid));
      int id = Marshal.ReadInt16(r, 40) & 0xffff; int pid = Marshal.ReadInt32(r, 12);
      int len = Marshal.ReadInt16(r, 86) & 0xffff; IntPtr d = Marshal.ReadIntPtr(r, 96);
      if (prov == KernelProcess && id == 1 && Marshal.ReadByte(r, 42) >= 3 && len > 60) {   // ProcessStart
        // v3+ (measured v4 on Windows 11 24H2): ProcessID u32, ProcessSequenceNumber u64,
        // CreateTime u64, ParentProcessID u32 @20, ParentProcessSequenceNumber u64,
        // SessionID, Flags, ProcessTokenElevationType, ProcessTokenIsElevated (u32 each),
        // MandatoryLabel SID @48 (8 + 4 * its sub-authority count), ImageName.
        int child = Marshal.ReadInt32(d, 0), par = Marshal.ReadInt32(d, 20);
        int sid = 8 + 4 * Marshal.ReadByte(d, 49);
        string img = Marshal.PtrToStringUni(new IntPtr(d.ToInt64() + 48 + sid));
        lock (lk) {
          if (parentOf.Count > 200000) { parentOf.Clear(); imageOf.Clear(); }
          parentOf[child] = par; imageOf[child] = img;
        }
        if (startedAt.Count > 200000) startedAt.Clear();
        startedAt[child] = at;
      } else if (prov == KernelFile && id == 12 && len > 32) {
        string path = Marshal.PtrToStringUni(new IntPtr(d.ToInt64() + 32), (len - 32) / 2).TrimEnd('\0');
        string low = path.ToLowerInvariant();
        // whatever the share is reached by, and with anything after the name
        if (low.Contains("\\aizakey-") && low.Contains("\\.credentials.json"))
          WriteOnce("file", low.EndsWith("\\claude\\.credentials.json") ? "key" : "path", pid, low, 10, at, () => ",\"path\":\"" + J(path) + "\"" + Exe(pid, at));
      } else if (prov == AuditApi && id == 5 && len >= 8) {
        int target = Marshal.ReadInt32(d, 0); uint access = (uint)Marshal.ReadInt32(d, 4);
        // "mem2": without those two, but with another right that is worth knowing of (counted by the backend)
        const uint Other = 0xF20C0042;
        if ((access & (0x30 | Other)) != 0 && target != pid && IsClaude(target))
          WriteOnce((access & 0x30) != 0 ? "mem" : "mem2", "mem", pid, Who(target) + "|" + access, (access & 0x30) != 0 ? 10 : 3600, at,
                    () => ",\"target\":" + target + ",\"access\":" + access + Exe(pid, at));
      }
    } catch (Exception) { }
  }
  public static void Stop() { IntPtr p = Props(); ControlTraceW(0, Session, p, 1); Marshal.FreeHGlobal(p); }
  public static void RunFor(string dir, int seconds) {   // a trial run (aiza-keywatch -Seconds N)
    var t = new Thread(() => Run(dir)); t.IsBackground = true; t.Start();
    Thread.Sleep(seconds * 1000); Stop(); t.Join(5000);
  }
  public static void Run(string dir) {
    logPath = Path.Combine(dir, "events.jsonl");
    number = LastNumber(logPath);
    log = new StreamWriter(logPath, true, new UTF8Encoding(false)); log.AutoFlush = true;
    if (log.BaseStream.Length > 0 && !EndsLine(logPath)) log.WriteLine();   // a record cut by a crash
    IntPtr props = Props(); ulong h;
    ControlTraceW(0, Session, props, 1);           // stop a session left over
    Marshal.FreeHGlobal(props); props = Props();
    int rc = StartTraceW(out h, Session, props);
    if (rc != 0) throw new Exception("StartTrace " + rc);
    session = h; Interlocked.Exchange(ref lastEvent, DateTime.UtcNow.Ticks);
    Guid g1 = KernelFile, g2 = AuditApi;
    rc = EnableTraceEx2(h, ref g1, 1, 4, 0x80, 0, 0, IntPtr.Zero);         // KERNEL_FILE_KEYWORD_CREATE
    if (rc != 0) throw new Exception("Enable Kernel-File " + rc);
    rc = EnableTraceEx2(h, ref g2, 1, 4, 0, 0, 0, IntPtr.Zero);
    if (rc != 0) throw new Exception("Enable Audit-API " + rc);
    Guid g3 = KernelProcess;
    rc = EnableTraceEx2(h, ref g3, 1, 4, 0x10, 0, 0, IntPtr.Zero);         // WINEVENT_KEYWORD_PROCESS
    if (rc != 0) throw new Exception("Enable Kernel-Process " + rc);
    Snapshot();
    IntPtr lf = Marshal.AllocHGlobal(448); for (int i = 0; i < 448; i++) Marshal.WriteByte(lf, i, 0);
    Marshal.WriteIntPtr(lf, 8, Marshal.StringToHGlobalUni(Session));        // LoggerName
    Marshal.WriteInt32(lf, 28, 0x10000100);                                // REAL_TIME | EVENT_RECORD
    keep = new Callback(OnEvent);
    Marshal.WriteIntPtr(lf, 424, Marshal.GetFunctionPointerForDelegate(keep));  // EventRecordCallback
    ulong th = OpenTraceW(lf);
    if (th == ulong.MaxValue) throw new Exception("OpenTrace " + Marshal.GetLastWin32Error());
    new Thread(() => { while (true) {
      Write("alive", Pace()); Thread.Sleep(55000);
      // an open of its own, so that the trace has an event to take up on a quiet machine too
      try { new FileStream(logPath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete).Dispose(); } catch (Exception) { }
      Thread.Sleep(5000);
    } }) { IsBackground = true }.Start();
    Write("start", ",\"pid\":" + Process.GetCurrentProcess().Id);
    rc = ProcessTrace(new ulong[] { th }, 1, IntPtr.Zero, IntPtr.Zero);   // returns when the session is stopped
    Write("stop", ",\"rc\":" + rc);
  }
}
"@
if ($Seconds -gt 0) { [AizaKeyWatch]::RunFor($dir, $Seconds) } else { [AizaKeyWatch]::Run($dir) }
