"""Build a static, clearly labelled demo from the real simple UI; no network calls."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'docs'


def write(path,text):
    with path.open('w',encoding='utf-8',newline='\n') as handle:handle.write(text)


def build():
    OUT.mkdir(exist_ok=True)
    html=(ROOT/'static/simple.html').read_text(encoding='utf-8')
    html=html.replace('<title>Find my iPhone at home</title>', '<title>iPhone Finder — interactive demo</title>')
    html=html.replace('<link rel="stylesheet" href="/simple.css">', '<link rel="stylesheet" href="simple.css">')
    html=html.replace('<script src="/simple_model.js" defer></script><script src="/simple.js" defer></script>',
        '<script src="pages-demo.js" defer></script><script src="simple_model.js" defer></script><script src="simple.js" defer></script>')
    html=html.replace('href="/simple"', 'href="./"')
    html=html.replace('href="/" target="_blank" rel="noreferrer" class="subtle-link">Advanced dashboard',
        'href="https://github.com/az9713/iphone-finder" class="subtle-link">Source and Windows download')
    html=html.replace('<div class="page">', '''<div class="page">
    <aside class="demo-notice"><strong>Interactive demo — synthetic signals only.</strong> This website cannot scan Bluetooth or locate a phone. Example checks finish quickly; the Windows app measures for 20 seconds per room.</aside>''')
    html=html.replace('Let’s find your iPhone.', 'Try the iPhone finder.')
    html=html.replace('Three room visits. All matching signals checked together.', 'Explore the workflow using five synthetic signals.')
    install='''<section class="demo-install"><h2>Run a real search on Windows</h2>
    <p>Download and unzip the source. Install Python 3.10 or newer, run <strong>Setup Bluetooth Finder.cmd</strong>, then open <strong>Start Simple iPhone Finder.cmd</strong>.</p>
    <a class="primary-button" href="https://github.com/az9713/iphone-finder/archive/refs/heads/main.zip">Download Windows source</a>
    <a class="text-button" href="https://github.com/az9713/iphone-finder#readme">Read setup and limitations</a>
    <a class="text-button" href="how-it-works.html">How it works: technology and code</a>
    <p class="small">The local app uses the laptop’s Bluetooth receiver. This demo makes no scanner, account or location requests.</p></section>'''
    html=html.replace('    <section id="laptop-search"', install+'\n    <section id="laptop-search"',1)
    html=html.replace('Start searching from this laptop.', 'Start the example search.')
    html=html.replace('No phone, QR code or Apple sign-in is needed. We’ll listen for iPhone names and Apple Bluetooth signals.',
        'This preview uses invented signals. No Bluetooth hardware or Apple account is accessed.')
    html=html.replace('Take the laptop into a room, press its button and hold still for 20 seconds. Every matching signal heard during that check is included automatically. Then visit the other two rooms.',
        'Press each room button to display synthetic measurements. Try all three again to see the repeated-comparison explanation.')
    html=html.replace('Your results stay in this search, including after a page refresh. Starting a new search clears them.',
        'Example results reset on refresh. In the Windows app, completed room checks stay in memory until a new search or server restart.')
    html=html.replace('Separate simple interface. Your original Wi-Fi dashboard is still available.',
        'Static interactive preview. Live Bluetooth search and the advanced Wi-Fi dashboard run in the Windows app.')
    html=html.replace('<meta charset="utf-8">', '<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'self\'; script-src \'self\'; style-src \'self\'; img-src \'self\' data:; connect-src \'none\'; object-src \'none\'; base-uri \'self\'; form-action \'none\'">')
    write(OUT/'index.html',html)
    css=(ROOT/'static/simple.css').read_text(encoding='utf-8')
    css+='\n.demo-notice{position:sticky;top:0;z-index:10;background:#362e2c;border:1px solid #eed09c;color:#eed09c;padding:12px 16px;font-size:13px}.demo-notice strong{display:block}.demo-install{padding:20px;background:var(--panel);border:1px solid var(--line);border-radius:8px}.demo-install p{font-size:14px}.demo-install .text-button{display:inline-block;margin-left:14px}.demo-install .small{margin:15px 0 0}\n'
    write(OUT/'simple.css',css)
    js=(ROOT/'static/simple.js').read_text(encoding='utf-8')
    js=js.replace('Search with this laptop','Try example search').replace('Start a new search','Restart example search')
    js=js.replace('Listening for nearby iPhone names and Apple signals…','Showing synthetic example signals — no live scan')
    js=js.replace('Start a search to check your rooms','Start the example search')
    js=js.replace('Go to any room with the laptop','Try the three room buttons')
    js=js.replace('Click the room you are in and hold still for 20 seconds. Then take the laptop to the next room. No signal selection is needed.',
        'Click each room button to see synthetic readings. The demo finishes quickly; live checks take 20 seconds in the Windows app.')
    js=js.replace('Keep the laptop facing the same way. All matching signals are measured together.',
        'Example data only. No radio measurements are being taken.')
    js=js.replace('Your three room checks are saved','Your three example room checks are saved')
    js=js.replace('Your saved results remain below. Starting a new search clears them.',
        'Your example results remain below. Refreshing or restarting the demo clears them.')
    write(OUT/'simple.js',js)
    write(OUT/'simple_model.js',(ROOT/'static/simple_model.js').read_text(encoding='utf-8'))
    write(OUT/'pages-demo.js',(ROOT/'scripts/pages-demo.js').read_text(encoding='utf-8'))
    write(OUT/'.nojekyll','')
    print('Built six static demo files in docs/. No live measurements included.')


if __name__=='__main__':build()
