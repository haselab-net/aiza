"""The sticky tabs must not cover the bottom edge of the passkey notice."""
import unittest

from test_page_top_bar import probe, run_page, CHROME


@unittest.skipUnless(CHROME, "needs Chromium")
class LockedNotice(unittest.TestCase):
    def test_notice_and_sticky_tabs(self):
        frames = """
        for (const [w,h] of [[320,640],[390,844],[740,320],[1280,720]]) {
          const f=document.createElement('iframe');
          f.id='w'+w;
          f.style.cssText='width:'+w+'px;height:'+h+'px;border:0;max-width:none';
          f.src=location.pathname+'?width='+w;
          document.body.appendChild(f);
        }
        """
        measure = """
        out.rows=[];
        for (const w of [320,390,740,1280]) {
          const d=document.getElementById('w'+w).contentDocument;
          const bar=d.querySelector('.locked-bar'), btn=bar.querySelector('button');
          const label=bar.querySelector('.locked-text'), tabs=d.getElementById('tree-filter');
          bar.hidden=false;
          bar.style.display='flex';
          label.textContent='🔒 12 件のチャットとシェルは、パスキーで解錠するまで名前を隠しています';
          for (const word of ['🔓 解錠して表示','🔓 解錠する(どこかを押すと出ます)']) {
            btn.textContent=word;
            const b=bar.getBoundingClientRect(), r=btn.getBoundingClientRect();
            out.rows.push({w, gap:tabs.getBoundingClientRect().top-b.bottom,
              fits:b.width>0 && b.height>0 && r.width>0 && r.right<=b.right && r.bottom<=b.bottom &&
                btn.scrollWidth<=btn.clientWidth+1 && btn.scrollHeight<=btn.clientHeight+1 &&
                label.getBoundingClientRect().width>=Math.min(160,b.width*0.6)});
          }
          bar.hidden=true;
          bar.style.display='none';
          out.rows.push({w,hidden:bar.offsetHeight===0});
        }
        """
        out=run_page(probe([(frames,2800),(measure,100)]),{},7000,start="/work",width=1350)
        self.assertEqual(len(out.get("rows",[])),12)
        for row in out["rows"]:
            with self.subTest(row=row):
                if "hidden" in row:
                    self.assertTrue(row["hidden"])
                else:
                    self.assertGreaterEqual(row["gap"],0)
                    self.assertTrue(row["fits"])
