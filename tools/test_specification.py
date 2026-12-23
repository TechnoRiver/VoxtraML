"""Check every complete XML example and optionally exercise Studio in Chromium."""
from pathlib import Path
import sys, os, re, subprocess
root=Path(__file__).resolve().parents[1]
examples=sorted((root/'examples/specification').glob('*.voxtraml'))
if (root/'SPECIFICATION.md').is_file():
    blocks=re.findall(r'```xml\n([\s\S]*?)\n```',(root/'SPECIFICATION.md').read_text(encoding='utf8'))
    assert [x.read_text(encoding='utf8').strip() for x in examples]==blocks
subprocess.run([sys.executable,str(root/'tools/validate_voxtraml.py'),*map(str,examples)],check=True)
if '--browser' not in sys.argv:
    sys.exit(0)
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path=os.getenv('CHROMIUM') or None,args=['--enable-unsafe-swiftshader','--use-gl=angle','--use-angle=swiftshader'])
    p=b.new_page(offline=True)
    errors=[]
    p.on('pageerror',lambda e:errors.append(str(e)))
    p.on('console',lambda m:errors.append(m.text[:400]) if m.type=='error' else None)
    p.goto((root/'START.html').as_uri())
    p.wait_for_url('**/voxtraml-studio.html')
    p.wait_for_function('window.__studioReady && __head3d.loaded')
    for idx,file in enumerate(examples):
        xml=file.read_text(encoding='utf8')
        result=p.evaluate("""async xml=>{
          document.getElementById('xmlEditor').value=xml;
          await __studio.renderEditedXml(false);
          if(document.getElementById('xmlStatus').textContent!=='Rendered')throw Error(document.getElementById('xmlStatus').textContent);
          const pose=t=>{__studio.seekTo(t);return __head3d.params.morphs};
          const curve=__studio.jaliFacsAt(200);
          return [__studio.samples.length,pose(75),pose(225),pose(455),curve];
        }""",xml)
        assert result[0]>0
        if idx==0:
            assert result[1]['viseme_PP']>.85 and result[1]['jawOpen']<.001
            assert result[2]['jawOpen']>.15 and result[3]['viseme_FF']>.65
        if idx==1:
            assert result[1]['viseme_FF']>.6 and result[3]['viseme_FF']>.6
        if idx==2:
            assert abs(result[4]['facs']['AU01']-.65)<1e-4 and result[2]['browInnerUp']>.45
        print(file.name,'rendered',result[0],'samples')
    assert not errors,errors
    b.close()
