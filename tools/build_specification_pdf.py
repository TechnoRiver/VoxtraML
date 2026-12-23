"""Rebuild the specification from Markdown. Requires Pandoc and Playwright Chromium."""
from pathlib import Path
import subprocess,os
from playwright.sync_api import sync_playwright
d=Path(__file__).resolve().parents[1]
md=(d/'SPECIFICATION.md').read_text(encoding='utf8')
css="""
@page{size:A4;margin:0}
*{box-sizing:border-box}
body{margin:0;color:#183247;font-family:"Inter","Noto Sans",sans-serif;font-size:14.25px;line-height:1.49;print-color-adjust:exact;-webkit-print-color-adjust:exact}
section{position:relative;width:210mm;height:297mm;padding:23mm 17mm 18mm;break-after:page;background:white}
section:last-of-type{break-after:auto}
header,footer{position:absolute;left:17mm;right:17mm;display:flex;justify-content:space-between;align-items:center;font-size:10.8px;font-weight:600;letter-spacing:.09em;text-transform:uppercase;color:#506677}
header{top:11mm;padding-bottom:9px;border-bottom:1px solid #cbdce0}
header b{letter-spacing:.14em;color:#057c78;font-size:12px}
footer{bottom:9mm;padding-top:9px;border-top:1px solid #cbdce0}
footer b{font-variant-numeric:tabular-nums;color:#007773}
h1,h2,h3{line-height:1.2;letter-spacing:-.025em;margin:0;color:#102c45}
h1{font-size:3.05em;max-width:11em;border-left:7px solid #0d9a93;padding:7px 0 8px 19px;margin-bottom:1em}
h2{font-size:1.96em;margin:0 0 .60em}
h3{color:#087470;font-size:1.28em;margin:1.14em 0 .58em}
article>h3:first-child{font-size:1.72em;margin:0 0 .72em;color:#102c45}
p{margin:0 0 .83em}
li{padding-left:.27em;margin:.5em 0}
ul,ol{padding-left:1.52em;margin:.65em 0}
li::marker{color:#087470;font-weight:700}
strong{font-weight:650}
a{color:#006c72;text-decoration:none}
table{border-collapse:collapse;width:100%;font-size:.91em;line-height:1.36;margin:1em 0 1.12em}
td,th{padding:.44em .67em;border-bottom:1px solid #d5e2e7;vertical-align:top;text-align:left}
tr:nth-child(even){background:#f1f6f8}
th{color:white;font-weight:600;background:#173952}
td:first-child{font-weight:600;min-width:8.6em}
td>p{margin:0}
code{font-family:"DejaVu Sans Mono",monospace;font-size:.91em;color:#075e69;overflow-wrap:anywhere}
pre{padding:1.02em 1.22em;margin:.85em 0 1.1em;background:#edf4f7;border-left:3px solid #088783;line-height:1.45;white-space:pre-wrap;overflow-wrap:anywhere}
pre code{font-size:.9em;color:#183247}
blockquote{background:#e1f4f1;border-left:3px solid #149f97;margin:1.2em 0 0;padding:.9em 1.1em}
blockquote p{margin:0}
.ref table{font-size:.93em;line-height:1.23}
.ref td,.ref th{padding:.32em .54em}
.ref td:first-child{width:20%}
.ref td:nth-child(2){width:41%}
.ref tr:has(td:first-child:not(:empty)){border-top:1px solid #95b5bc}
.ref table code{font-size:.96em}
.vis td,.vis th{padding:.33em .75em}
.vis td:first-child{min-width:4em}
.cover ol{columns:2;column-gap:1.9em}
.cover li{margin:.1em 0 .55em;break-inside:avoid}
.cover h1{margin-bottom:.46em}
.cover article>p:first-of-type{color:#087470;font-size:1.2em}
.cover article>p:nth-of-type(2){color:#546e7a}
"""
html='<!doctype html><html lang="en"><meta charset="utf-8"><title>VoxtraML 1.0 Specification · Studio compatibility revision</title><style>'+css+'</style><body>'
parts=md.split('<!-- page -->')
for i,part in enumerate(parts):
 page=subprocess.check_output(['pandoc','-f','gfm','-t','html5','--wrap=none','--no-highlight'],input=part.encode()).decode()
 cls='cover' if i==0 else 'ref' if 'Type or allowed values' in page else 'vis' if 'Studio IPA' in page else ''
 category='Reference edition' if not i else 'Format' if i<4 else 'Schema' if i<12 else 'Articulation' if i<14 else 'Renderer' if i<17 else 'Examples'
 html+=f'<section class="{cls}"><header><b>VoxtraML &nbsp; / &nbsp; 1.0</b><span>{category}</span></header><article>{page}</article><footer><span>Specification &nbsp; · &nbsp; Studio edition</span><b>{i+1:02d} &nbsp; / &nbsp; {len(parts):02d}</b></footer></section>'
html+='</body></html>'

with sync_playwright() as pw:
 b=pw.chromium.launch(executable_path=os.getenv('CHROMIUM') or None)
 p=b.new_page(offline=True)
 p.set_content(html)
 p.emulate_media(media='print')
 metrics=p.evaluate("""async()=>{await document.fonts.ready;return [...document.querySelectorAll('article')].map((a,i)=>{
    let size=15.3;
    do{a.style.fontSize=size+'px';if(a.offsetHeight<958)break;size-=.1}while(size>9);
    return [i+1,Math.round(size*10)/10,a.offsetHeight,a.scrollWidth-a.offsetWidth]
  })}""")
 if any(h>958 or spill>0 or size<11 for _,size,h,spill in metrics):
    raise SystemExit("Page overflow or small type. Adjust page breaks in the source. "+str(metrics))
 p.pdf(path=str(d/'VoxtraML-1.0-Specification.pdf'),print_background=True,prefer_css_page_size=True,tagged=True,outline=True)
 b.close()
