"""Developer-only offline browser test. Needs Playwright Chromium and ffprobe."""
from pathlib import Path
import argparse
import json
import os
import subprocess
import tempfile
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--project', type=Path, help='Also open an embedded-audio project and cancel its export')
parser.add_argument('--neural', action='store_true', help='Run the offline English acoustic model')
opts = parser.parse_args()
errors = []

def inspect(movie):
    data = json.loads(subprocess.check_output([
        'ffprobe', '-loglevel', 'error', '-show_streams', '-show_frames',
        '-show_entries', 'stream=codec_type,channels:frame=media_type,pts_time',
        '-of', 'json', str(movie)]))
    assert {x['codec_type'] for x in data['streams']} == {'audio', 'video'}
    pts = [float(x['pts_time']) for x in data['frames'] if x['media_type'] == 'video']
    assert len(pts) == 24, len(pts)
    assert all(abs(t - i/24) < .0011 for i,t in enumerate(pts)), pts
    print('All 24 video timestamps and the audio stream checked')

with sync_playwright() as pw, tempfile.TemporaryDirectory() as tmp:
    browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM') or None,
        args=['--enable-unsafe-swiftshader','--use-gl=angle','--use-angle=swiftshader'])
    p = browser.new_page(offline=True,accept_downloads=True)
    p.set_default_timeout(180000)
    p.on('pageerror', lambda e: errors.append(str(e)))
    p.on('console', lambda m: errors.append(m.text[:240]) if m.type == 'error' else None)
    p.goto((root/'START.html').as_uri())
    p.wait_for_url('**/voxtraml-studio.html')
    p.wait_for_function('window.__studioReady && __head3d.loaded')
    p.select_option('#exportFPS','24')
    p.select_option('#exportSize','360')
    if opts.project:
        p.set_input_files('#fileInput',str(opts.project.resolve()))
        p.wait_for_function('document.querySelector("#xmlStatus").textContent.startsWith("Loaded ")')
        print('Loaded project, samples',p.evaluate('__studio.samples.length'))
        p.click('#recordLoaded')
        p.wait_for_function('window.__recInfo?.frames>=2')
        p.evaluate('document.querySelector("#recordLoaded").click()')
        p.wait_for_function('!window.voxExporting && !__studio.recorder.busy')
        assert p.evaluate('__recInfo.cancelled && !document.querySelector("#exportFPS").disabled')
        print('Cancellation and control restoration checked')
    p.click('#detAudioFile summary')
    p.set_input_files('#audioFileInput',str(root/'examples/neural/heart.wav'))
    p.wait_for_function('!document.querySelector("#btnAudioSynth").disabled')
    p.select_option('#audioMode','neural' if opts.neural else 'fast')
    p.fill('#audioDurNum','1')
    p.locator('#audioDurNum').blur()
    p.click('#btnAudioSynth')
    p.wait_for_function('window.__audioSync?.duration===1')
    p.evaluate('document.querySelector("#audioPlayer").pause()')
    print('Preview',p.evaluate('[__audioSync.mode,__audioSync.segments]'))
    if opts.neural:
        assert p.evaluate('__audioSync.mode.includes("neural")')
        p.evaluate('() => {VoxAlign.decode=()=>{throw Error("Expected cache hit")}}')
    with p.expect_download() as result:
        p.click('#btnAudioRecord')
    dest=Path(tmp)/'test.webm'
    result.value.save_as(dest)
    inspect(dest)
    assert not errors, errors
    browser.close()
