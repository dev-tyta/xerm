"""Dark, calm, dense styling. Tokens come from the approved mockup (mockups/index.html)."""

CSS = b"""
* { font-family: Inter, "Cantarell", sans-serif; }
window, .app { background: #0f1216; color: #e7ecf2; }
.rail { background: #0b0d10; border-right: 1px solid #262e38; padding: 8px 4px; }
.railbtn { text-shadow: none; -gtk-icon-shadow: none; background: transparent; border: 0; border-radius: 6px; color: #9aa7b6; padding: 8px 6px; min-width: 44px; box-shadow: none; }
.railbtn:hover { background: #1b2128; }
.railbtn:checked { background: #1b2128; color: #e7ecf2; }
.top { background: #0b0d10; border-bottom: 1px solid #262e38; padding: 0 16px; min-height: 44px; }
.brand { font-weight: 700; font-size: 16px; }
.sys { color: #9aa7b6; font-size: 12.5px; }
.group { color: #9aa7b6; font-size: 11.5px; font-weight: 600; padding: 12px 16px 4px 16px; background: transparent; }
list, row { background: transparent; }
row.agent { color: #e7ecf2; border-bottom: 1px solid #1e252d; padding: 8px 16px; }
row.agent:selected { background: #1b2128; color: #e7ecf2; }
.st-working { color: #6ea8ff; } .st-waiting { color: #f0b54a; font-weight: 600; }
.st-done { color: #52c28b; } .st-idle { color: #8693a3; }
.proj { color: #e7ecf2; font-weight: 600; font-size: 13.5px; }
.dim { color: #9aa7b6; font-size: 12.5px; } .faint { color: #7f8c9b; font-size: 11.5px; }
.chip { background: #1b2128; border: 1px solid #262e38; border-radius: 6px; padding: 0 6px; color: #9aa7b6; font-size: 11.5px; }
progressbar trough { background: #262e38; min-height: 4px; min-width: 80px; border-radius: 2px; }
progressbar progress { background: #6ea8ff; min-height: 4px; border-radius: 2px; }
.panel { background: #151a20; border-right: 1px solid #262e38; padding: 16px; }
.panel-h { color: #7f8c9b; font-size: 11.5px; font-weight: 600; margin-top: 12px; }
.notice { background: #151a20; border: 1px solid #262e38; border-radius: 10px; padding: 24px; color: #9aa7b6; }
.offline { color: #ff7a70; font-weight: 600; }
button.suggested { background: #6ea8ff; color: #0f1216; border-radius: 6px; border: 0; box-shadow: none; font-weight: 600; }
button.warn { background: #3a2a1a; color: #f0b54a; border-radius: 6px; border: 1px solid #5a4425; box-shadow: none; }
entry { background: #151a20; color: #e7ecf2; border: 1px solid #262e38; border-radius: 6px; min-height: 30px; }
*:focus { outline: 2px solid #6ea8ff; outline-offset: -2px; }
"""
