"""Regenerate the offline Studio articulation menu and its XML fixtures."""
import json, subprocess, sys
from pathlib import Path
root = Path(__file__).resolve().parents[1]
out = root/'examples/articulation'
out.mkdir(exist_ok=True)
clips = {}
for name, line, rate in [
    ('Seal', 'Baby, pop a bubble.', 135),
    ('Contact', 'Five very fine feathers.', 150),
    ('Glide', 'My boy, how high can you go?', 130),
    ('Contrast', 'We see two blue moons.', 165),
    ('Hiss', 'She sells shiny shoes.', 185),
]:
    path = out/(name.lower()+'.voxtraml')
    subprocess.run([sys.executable, str(root/'voxtraml_tts.py'), '--no-espeak',
                    '--title', name, '--wpm', str(rate), '-', '-o', str(path)],
                   input=line, text=True, check=True)
    clips[name+' · '+line] = path.read_text(encoding='utf8')
(root/'webapps/assets/drills.js').write_text('window.voxDrills = '+json.dumps(clips)+';\n', encoding='utf8')
tracks = {}
for source in sorted((root/'examples/natural_from_webapp').glob('*.voxtraml')):
    tracks[source.stem.split('_',1)[1].title()] = source.read_text(encoding='utf8')
with (root/'webapps/assets/drills.js').open('a',encoding='utf8') as js:
    js.write('window.voxConnected = '+json.dumps(tracks)+';\n')
