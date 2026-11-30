"""HTML/CSS/JS single-page application template for the V9-V10 preview portal.

Designed for 100% offline/file:// and localhost HTTP compatibility:
- Zero external CDN dependencies (instant load under file:// and offline).
- Waveshare 3.97" (800x480) e-Paper simulated hardware shell with interactive
  right-side 3-way rocker dial + BOOT + PWR schematic vs. clean raw pixel mode.
- Full 5-tab interactive studio:
  1) Firmware Panorama & 12 ActionHint Anti-Stuck Guides
  2) Built-in Games (0-3 Stars + 8 V10 Cognitive/SEL/Safety) & Synth Jukebox
     (10 Melodies + 10 Drum Rhythms + 10 Instruments)
  3) 9 KPG1 Interactive Course Simulator (mouse + keyboard Up/Down/Enter)
  4) 11+ Picture Books & KPB2 v4 In-Page Interactive Reader (Shake/Flip/Dial)
  5) Full Mandarin Voice Audition & Adult Review Table (sequential group play)
"""

from __future__ import annotations

import json


CSS_STYLES = r"""
:root {
  color-scheme: light;
  --bg-desk: #f5efe3;
  --bg-desk-deep: #ebe2d0;
  --bg-card: #fffdf8;
  --bg-card-alt: #f9f5eb;
  --bg-elevated: #ffffff;
  --ink-900: #1b2420;
  --ink-700: #394841;
  --ink-500: #5f6f67;
  --ink-300: #9aa79f;
  --line-soft: #dfd5c2;
  --line-strong: #c6b89f;
  --accent: #d45834;
  --accent-hover: #b94423;
  --accent-soft: #fbeae3;
  --sage: #2e6a4f;
  --sage-soft: #e3f1ea;
  --gold: #cf9019;
  --gold-soft: #fdf3dc;
  --sky: #2f657d;
  --sky-soft: #e3eff5;
  --plum: #734768;
  --plum-soft: #f3e8f0;
  --epd-paper: #f4f2eb;
  --epd-shell: #eae3d4;
  --epd-shell-edge: #cfc4ae;
  --epd-ink: #161817;
  --shadow-sm: 0 2px 8px rgba(27, 36, 32, 0.06);
  --shadow-md: 0 10px 28px rgba(27, 36, 32, 0.09);
  --shadow-lg: 0 20px 50px rgba(27, 36, 32, 0.16);
  --radius-sm: 10px;
  --radius-md: 16px;
  --radius-lg: 24px;
  --font-display: "YouYuan", "STKaiti", "KaiTi", "LXGW WenKai", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei UI", sans-serif;
  --font-body: "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei UI", "Source Han Sans SC", "Noto Sans CJK SC", sans-serif;
  --font-mono: "JetBrains Mono", "Cascadia Mono", "Consolas", "SFMono-Regular", monospace;
}

*, *::before, *::after {
  box-sizing: border-box;
}

html {
  scroll-behavior: smooth;
}

body {
  margin: 0;
  min-height: 100vh;
  background-color: var(--bg-desk);
  background-image:
    radial-gradient(circle at 12% 8%, rgba(212, 88, 52, 0.08), transparent 34%),
    radial-gradient(circle at 88% 14%, rgba(46, 106, 79, 0.08), transparent 36%),
    radial-gradient(rgba(27, 36, 32, 0.045) 1px, transparent 1px);
  background-size: 100% 100%, 100% 100%, 22px 22px;
  color: var(--ink-900);
  font-family: var(--font-body);
  font-size: 15px;
  line-height: 1.55;
  padding-bottom: 96px;
}

button, input, select {
  font: inherit;
}

button {
  cursor: pointer;
}

button:focus-visible, input:focus-visible, [tabindex]:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

/* ---------------- Top Hero & Sticky Studio Header ---------------- */
.portal-header {
  background: linear-gradient(180deg, #fbf7ee 0%, #f3ecdd 100%);
  border-bottom: 1px solid var(--line-strong);
  box-shadow: var(--shadow-sm);
}

.header-inner {
  max-width: 1480px;
  margin: 0 auto;
  padding: 20px 24px 14px;
}

.brand-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.brand-identity {
  display: flex;
  align-items: center;
  gap: 14px;
}

.mascot-badge {
  width: 56px;
  height: 56px;
  border-radius: 18px;
  background: var(--epd-paper);
  border: 2px solid var(--ink-900);
  box-shadow: 3px 3px 0 var(--ink-900);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.brand-title-wrap h1 {
  margin: 0;
  font-family: var(--font-display);
  font-size: clamp(21px, 2.4vw, 29px);
  font-weight: 800;
  letter-spacing: 0.01em;
  color: var(--ink-900);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.version-stamp {
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 700;
  padding: 3px 9px;
  border-radius: 999px;
  background: var(--accent);
  color: #fff;
  letter-spacing: 0.04em;
}

.brand-subtitle {
  margin: 4px 0 0;
  color: var(--ink-500);
  font-size: 13.5px;
}

.global-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.search-box {
  position: relative;
  display: flex;
  align-items: center;
}

.search-box input {
  width: min(320px, 76vw);
  padding: 9px 34px 9px 36px;
  border-radius: 999px;
  border: 1.5px solid var(--line-strong);
  background: var(--bg-elevated);
  color: var(--ink-900);
  font-size: 14px;
  transition: border-color 0.18s ease, box-shadow 0.18s ease;
}

.search-box input:focus {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px rgba(212, 88, 52, 0.14);
  outline: none;
}

.search-icon {
  position: absolute;
  left: 12px;
  color: var(--ink-500);
  pointer-events: none;
  font-size: 14px;
}

.search-clear {
  position: absolute;
  right: 8px;
  width: 22px;
  height: 22px;
  border: none;
  border-radius: 50%;
  background: var(--bg-desk-deep);
  color: var(--ink-700);
  font-size: 13px;
  line-height: 1;
  display: none;
  align-items: center;
  justify-content: center;
}

.search-clear.visible {
  display: inline-flex;
}

.segmented-toggle {
  display: inline-flex;
  background: var(--bg-desk-deep);
  padding: 3px;
  border-radius: 999px;
  border: 1px solid var(--line-strong);
}

.segmented-toggle button {
  border: none;
  background: transparent;
  color: var(--ink-700);
  padding: 6px 13px;
  border-radius: 999px;
  font-size: 13px;
  font-weight: 600;
  transition: all 0.16s ease;
  white-space: nowrap;
}

.segmented-toggle button.active {
  background: var(--ink-900);
  color: #fff;
  box-shadow: 0 2px 6px rgba(27, 36, 32, 0.2);
}

.pill-toggle-btn {
  border: 1.5px solid var(--line-strong);
  background: var(--bg-elevated);
  color: var(--ink-700);
  padding: 7px 13px;
  border-radius: 999px;
  font-size: 13px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  transition: all 0.15s ease;
}

.pill-toggle-btn[aria-pressed="true"] {
  border-color: var(--sage);
  background: var(--sage-soft);
  color: var(--sage);
}

/* ---------------- Panorama Stats Strip ---------------- */
.stats-strip {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 10px;
  margin-top: 16px;
}

@media (max-width: 1040px) {
  .stats-strip {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (max-width: 640px) {
  .stats-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

.stat-tile {
  text-align: left;
  background: var(--bg-card);
  border: 1px solid var(--line-soft);
  border-radius: var(--radius-md);
  padding: 11px 14px;
  display: flex;
  align-items: center;
  gap: 12px;
  transition: transform 0.16s ease, border-color 0.16s ease, box-shadow 0.16s ease;
}

.stat-tile:hover {
  transform: translateY(-2px);
  border-color: var(--accent);
  box-shadow: var(--shadow-sm);
}

.stat-icon {
  width: 40px;
  height: 40px;
  border-radius: 12px;
  display: grid;
  place-items: center;
  font-size: 20px;
  flex-shrink: 0;
}

.stat-icon.s-screens { background: var(--accent-soft); color: var(--accent); }
.stat-icon.s-games   { background: var(--gold-soft); color: var(--gold); }
.stat-icon.s-courses { background: var(--sage-soft); color: var(--sage); }
.stat-icon.s-books   { background: var(--sky-soft); color: var(--sky); }
.stat-icon.s-voices  { background: var(--plum-soft); color: var(--plum); }

.stat-meta {
  min-width: 0;
}

.stat-value {
  font-family: var(--font-mono);
  font-size: 21px;
  font-weight: 800;
  line-height: 1.15;
  color: var(--ink-900);
}

.stat-label {
  font-size: 12.5px;
  color: var(--ink-500);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* ---------------- Sticky Main Tab Navigation ---------------- */
.tabs-nav-bar {
  position: sticky;
  top: 0;
  z-index: 40;
  background: rgba(245, 239, 227, 0.92);
  backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--line-strong);
}

.tabs-nav-inner {
  max-width: 1480px;
  margin: 0 auto;
  padding: 8px 24px;
  display: flex;
  gap: 8px;
  overflow-x: auto;
  scrollbar-width: thin;
}

.main-tab-btn {
  border: 1.5px solid transparent;
  background: transparent;
  color: var(--ink-700);
  padding: 9px 16px;
  border-radius: 12px;
  font-weight: 700;
  font-size: 14px;
  white-space: nowrap;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  transition: all 0.16s ease;
}

.main-tab-btn:hover {
  background: rgba(255, 255, 255, 0.65);
  color: var(--ink-900);
}

.main-tab-btn[aria-selected="true"] {
  background: var(--bg-elevated);
  color: var(--ink-900);
  border-color: var(--ink-900);
  box-shadow: 2px 2px 0 var(--ink-900);
}

.tab-count-badge {
  font-family: var(--font-mono);
  font-size: 11.5px;
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--bg-desk-deep);
  color: var(--ink-700);
}

.main-tab-btn[aria-selected="true"] .tab-count-badge {
  background: var(--accent-soft);
  color: var(--accent);
}

.tab-hit-badge {
  font-family: var(--font-mono);
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--accent);
  color: #fff;
  display: none;
}

.tab-hit-badge.has-hits {
  display: inline-block;
}

/* ---------------- Workspace Container & Panels ---------------- */
.portal-main {
  max-width: 1480px;
  margin: 0 auto;
  padding: 22px 24px 40px;
}

.tab-panel {
  display: none;
  animation: fadeSlideIn 0.22s ease-out;
}

.tab-panel.active {
  display: block;
}

@keyframes fadeSlideIn {
  from { opacity: 0; transform: translateY(6px); }
  to { opacity: 1; transform: translateY(0); }
}

.section-banner {
  background: var(--bg-card);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-lg);
  padding: 18px 22px;
  margin-bottom: 18px;
  box-shadow: var(--shadow-sm);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
}

.section-banner h2 {
  margin: 0 0 4px;
  font-family: var(--font-display);
  font-size: 21px;
  color: var(--ink-900);
}

.section-banner p {
  margin: 0;
  color: var(--ink-500);
  font-size: 14px;
}

.filter-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 18px;
}

.filter-chip {
  border: 1.5px solid var(--line-strong);
  background: var(--bg-card);
  color: var(--ink-700);
  padding: 7px 14px;
  border-radius: 999px;
  font-size: 13.5px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  transition: all 0.14s ease;
}

.filter-chip:hover {
  border-color: var(--ink-900);
  color: var(--ink-900);
}

.filter-chip.active {
  background: var(--ink-900);
  border-color: var(--ink-900);
  color: #fff;
}

.filter-chip .chip-num {
  font-family: var(--font-mono);
  font-size: 11.5px;
  opacity: 0.82;
}

/* ---------------- Waveshare 3.97" e-Paper Hardware Bezel ---------------- */
.epd-device {
  position: relative;
  background: linear-gradient(145deg, #f3ede0 0%, #e4dac6 100%);
  border: 2px solid #bdae94;
  border-radius: 22px;
  padding: 14px 48px 14px 16px;
  box-shadow:
    inset 0 2px 3px rgba(255, 255, 255, 0.75),
    inset 0 -3px 6px rgba(96, 82, 58, 0.14),
    0 8px 22px rgba(27, 36, 32, 0.11);
  transition: padding 0.2s ease, background 0.2s ease, border-radius 0.2s ease;
}

.epd-device.compact {
  padding: 10px 36px 10px 11px;
  border-radius: 16px;
}

.epd-top-silk {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-family: var(--font-mono);
  font-size: 10px;
  color: #7b705c;
  letter-spacing: 0.06em;
  margin-bottom: 6px;
  user-select: none;
}

.epd-device.compact .epd-top-silk {
  font-size: 9px;
  margin-bottom: 4px;
}

.epd-mic-dot {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.epd-mic-dot::before {
  content: "";
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: #4e4639;
  display: inline-block;
}

.epd-screen-well {
  position: relative;
  aspect-ratio: 800 / 480;
  width: 100%;
  background: var(--epd-paper);
  border: 2px solid #3c3a35;
  border-radius: 6px;
  overflow: hidden;
  box-shadow: inset 0 2px 6px rgba(0, 0, 0, 0.12);
}

.epd-screen-well img.epd-bitmap {
  width: 100%;
  height: 100%;
  object-fit: contain;
  display: block;
  image-rendering: -webkit-optimize-contrast;
  image-rendering: crisp-edges;
  background: var(--epd-paper);
}

/* Subtle e-ink matte sheen in bezel mode */
body[data-frame="bezel"] .epd-screen-well::after {
  content: "";
  position: absolute;
  inset: 0;
  pointer-events: none;
  background: linear-gradient(135deg, rgba(255, 255, 255, 0.09) 0%, rgba(244, 240, 228, 0.04) 55%, rgba(0, 0, 0, 0.03) 100%);
}

/* 4-corner Status Box Safe-Zone Reference Overlay */
.epd-safezone-overlay {
  position: absolute;
  inset: 0;
  pointer-events: none;
  display: none;
}

body[data-safezone="on"] .epd-safezone-overlay {
  display: block;
}

.sz-corner {
  position: absolute;
  border: 1.5px dashed rgba(212, 88, 52, 0.85);
  background: rgba(212, 88, 52, 0.09);
  font-family: var(--font-mono);
  font-size: 9px;
  color: var(--accent);
  padding: 1px 4px;
}

.sz-tl { top: 0; left: 0; width: 18%; height: 11%; }
.sz-tr { top: 0; right: 0; width: 18%; height: 11%; text-align: right; }
.sz-bl { bottom: 0; left: 0; width: 18%; height: 11%; }
.sz-br { bottom: 0; right: 0; width: 18%; height: 11%; text-align: right; }

/* Right-side Hardware Controls Rail (3-way Rocker Dial + BOOT + PWR) */
.epd-rail {
  position: absolute;
  top: 14px;
  bottom: 14px;
  right: 7px;
  width: 34px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  user-select: none;
}

.epd-device.compact .epd-rail {
  right: 5px;
  width: 26px;
  gap: 5px;
}

.rocker-group {
  display: flex;
  flex-direction: column;
  align-items: center;
  background: #d7ccb6;
  border: 1px solid #a6987d;
  border-radius: 14px;
  padding: 3px 2px;
  gap: 2px;
  box-shadow: inset 0 1px 2px rgba(0, 0, 0, 0.14);
}

.hw-btn {
  border: 1px solid #595246;
  background: #2e312f;
  color: #f4efe4;
  border-radius: 8px;
  width: 24px;
  height: 22px;
  font-size: 10px;
  font-family: var(--font-mono);
  font-weight: 700;
  padding: 0;
  display: grid;
  place-items: center;
  transition: transform 0.08s ease, background 0.12s ease;
}

.hw-btn:hover {
  background: var(--accent);
  border-color: var(--accent);
}

.hw-btn:active {
  transform: scale(0.92);
}

.epd-device.compact .hw-btn {
  width: 19px;
  height: 16px;
  font-size: 8px;
  border-radius: 5px;
}

.hw-btn.hw-side {
  width: 22px;
  height: 16px;
  border-radius: 6px;
  font-size: 8px;
  background: #4a4e4b;
}

.hw-btn.hw-pwr {
  background: #6b3b2e;
}

/* Clean Frameless Mode Override */
body[data-frame="clean"] .epd-device {
  background: transparent;
  border: none;
  padding: 0;
  border-radius: 10px;
  box-shadow: none;
}

body[data-frame="clean"] .epd-top-silk,
body[data-frame="clean"] .epd-rail {
  display: none;
}

body[data-frame="clean"] .epd-screen-well {
  border: 1.5px solid var(--line-strong);
  border-radius: 10px;
  box-shadow: var(--shadow-sm);
}

/* Physical interaction animations for KPB2 v4 simulator */
@keyframes animShake {
  0%, 100% { transform: translateX(0) rotate(0deg); }
  20% { transform: translateX(-8px) rotate(-1.8deg); }
  40% { transform: translateX(8px) rotate(1.8deg); }
  60% { transform: translateX(-6px) rotate(-1.2deg); }
  80% { transform: translateX(5px) rotate(1deg); }
}

@keyframes animFlip {
  0% { transform: perspective(900px) rotateX(0deg); }
  45% { transform: perspective(900px) rotateX(78deg) scale(0.96); filter: brightness(0.45); }
  100% { transform: perspective(900px) rotateX(0deg); filter: brightness(1); }
}

@keyframes animDial {
  0% { transform: scale(1); }
  40% { transform: scale(1.018) translateY(-3px); }
  100% { transform: scale(1); }
}

.epd-device.do-shake { animation: animShake 0.52s ease-in-out; }
.epd-device.do-flip  { animation: animFlip 0.68s ease-in-out; }
.epd-device.do-dial  { animation: animDial 0.38s ease-out; }

/* ---------------- Screen & Game Cards Grid ---------------- */
.cards-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 360px), 1fr));
  gap: 18px;
}

.screen-card {
  background: var(--bg-card);
  border: 1px solid var(--line-soft);
  border-radius: var(--radius-lg);
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 11px;
  box-shadow: var(--shadow-sm);
  transition: transform 0.16s ease, box-shadow 0.16s ease, border-color 0.16s ease;
}

.screen-card:hover {
  transform: translateY(-3px);
  box-shadow: var(--shadow-md);
  border-color: var(--line-strong);
}

.screen-card.gold-star-card {
  border: 2px solid var(--gold);
  box-shadow: 0 6px 20px rgba(207, 144, 25, 0.14);
}

.card-preview-trigger {
  position: relative;
  cursor: zoom-in;
}

.zoom-pill {
  position: absolute;
  bottom: 8px;
  right: 8px;
  z-index: 3;
  background: rgba(27, 36, 32, 0.78);
  color: #fff;
  font-size: 11.5px;
  padding: 3px 9px;
  border-radius: 999px;
  opacity: 0;
  transition: opacity 0.15s ease;
  pointer-events: none;
}

.card-preview-trigger:hover .zoom-pill {
  opacity: 1;
}

.card-badges-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11.5px;
  font-weight: 700;
  padding: 2px 9px;
  border-radius: 999px;
}

.badge-guide  { background: var(--accent-soft); color: var(--accent); }
.badge-home   { background: var(--sage-soft); color: var(--sage); }
.badge-care   { background: var(--sky-soft); color: var(--sky); }
.badge-parent { background: var(--plum-soft); color: var(--plum); }
.badge-game   { background: var(--gold-soft); color: #9a6806; }
.badge-new    { background: var(--accent); color: #fff; }
.badge-magic  { background: linear-gradient(135deg, #ffe9d6 0%, #ffd8b5 100%); color: #a63a16; border: 1.5px solid #e07a52; box-shadow: 0 2px 6px rgba(212, 88, 52, 0.16); }
.badge-voice  { font-family: var(--font-mono); background: var(--plum-soft); color: var(--plum); border: 1px solid rgba(115, 71, 104, 0.25); }
.badge-draft  { background: #fff3cd; color: #855a00; border: 1px solid #eed27c; }
.badge-mono   { font-family: var(--font-mono); background: var(--bg-desk-deep); color: var(--ink-700); font-weight: 600; }

.card-title {
  margin: 0;
  font-size: 16.5px;
  font-weight: 800;
  color: var(--ink-900);
  line-height: 1.3;
}

.card-subtitle {
  margin: 2px 0 0;
  font-size: 13px;
  color: var(--ink-500);
}

.guide-tip-box {
  background: var(--bg-card-alt);
  border-left: 3px solid var(--sage);
  border-radius: 8px;
  padding: 8px 11px;
  font-size: 12.8px;
  color: var(--ink-700);
}

.guide-tip-box strong {
  color: var(--sage);
}

.rule-quote-box {
  background: var(--gold-soft);
  border-left: 3px solid var(--gold);
  border-radius: 8px;
  padding: 7px 11px;
  font-size: 12.8px;
  color: #694905;
}

.card-actions {
  margin-top: auto;
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding-top: 4px;
}

.audio-btn {
  border: 1.5px solid var(--line-strong);
  background: var(--bg-elevated);
  color: var(--ink-900);
  padding: 6px 12px;
  border-radius: 999px;
  font-size: 12.8px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  transition: all 0.14s ease;
}

.audio-btn:hover {
  border-color: var(--accent);
  color: var(--accent);
  background: var(--accent-soft);
}

.audio-btn.primary-voice {
  background: var(--ink-900);
  border-color: var(--ink-900);
  color: #fff;
}

.audio-btn.primary-voice:hover {
  background: var(--accent);
  border-color: var(--accent);
}

.audio-btn.is-playing {
  background: var(--accent) !important;
  border-color: var(--accent) !important;
  color: #fff !important;
  box-shadow: 0 0 0 3px rgba(212, 88, 52, 0.22);
}

/* ---------------- ActionHint 12 Legend Strip (Tab 1) ---------------- */
.hint-legend-card {
  background: linear-gradient(135deg, #fffdf9 0%, #f8f1e3 100%);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-lg);
  padding: 16px 20px;
  margin-bottom: 18px;
}

.hint-legend-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}

.hint-legend-header h3 {
  margin: 0;
  font-size: 16px;
  font-family: var(--font-display);
}

.hint-pills-wrap {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
}

.hint-mini-pill {
  font-size: 12px;
  padding: 4px 10px;
  border-radius: 8px;
  background: var(--bg-elevated);
  border: 1px solid var(--line-soft);
  color: var(--ink-700);
}

.hint-mini-pill code {
  font-family: var(--font-mono);
  color: var(--accent);
  font-weight: 700;
}

/* ---------------- Tab 2: Synth Sound Studio Jukebox ---------------- */
.jukebox-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 24px;
}

@media (max-width: 1100px) {
  .jukebox-grid {
    grid-template-columns: 1fr;
  }
}

.jukebox-column {
  background: var(--bg-card);
  border: 1.5px solid var(--line-strong);
  border-radius: var(--radius-lg);
  padding: 16px;
  box-shadow: var(--shadow-sm);
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.jukebox-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  padding-bottom: 10px;
  border-bottom: 1px dashed var(--line-strong);
}

.jukebox-head h3 {
  margin: 0;
  font-family: var(--font-display);
  font-size: 17.5px;
}

.jukebox-head p {
  margin: 3px 0 0;
  font-size: 12.5px;
  color: var(--ink-500);
}

.track-list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(155px, 1fr));
  gap: 8px;
}

.track-chip {
  text-align: left;
  border: 1px solid var(--line-soft);
  background: var(--bg-card-alt);
  border-radius: 11px;
  padding: 8px 10px;
  display: flex;
  align-items: center;
  gap: 8px;
  transition: all 0.14s ease;
}

.track-chip:hover {
  border-color: var(--accent);
  background: var(--accent-soft);
}

.track-chip.is-playing {
  background: var(--ink-900);
  border-color: var(--ink-900);
  color: #fff;
}

.track-chip .t-idx {
  font-family: var(--font-mono);
  font-size: 11px;
  opacity: 0.7;
  flex-shrink: 0;
}

.track-chip .t-name {
  font-size: 13px;
  font-weight: 700;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* ---------------- Tab 3 & Tab 4: Two-Column Interactive Simulators ---------------- */
.studio-split {
  display: grid;
  grid-template-columns: 330px minmax(0, 1fr);
  gap: 22px;
  align-items: start;
}

@media (max-width: 980px) {
  .studio-split {
    grid-template-columns: 1fr;
  }
}

.catalog-sidebar {
  background: var(--bg-card);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-lg);
  padding: 14px;
  box-shadow: var(--shadow-sm);
  max-height: 78vh;
  overflow-y: auto;
}

.sidebar-title {
  margin: 2px 4px 10px;
  font-size: 14px;
  font-weight: 800;
  color: var(--ink-700);
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.catalog-item-btn {
  width: 100%;
  text-align: left;
  border: 1.5px solid transparent;
  background: transparent;
  border-radius: 13px;
  padding: 10px 12px;
  margin-bottom: 6px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  transition: all 0.14s ease;
}

.catalog-item-btn:hover {
  background: var(--bg-card-alt);
  border-color: var(--line-soft);
}

.catalog-item-btn.active {
  background: var(--bg-elevated);
  border-color: var(--ink-900);
  box-shadow: 2px 2px 0 var(--ink-900);
}

.catalog-item-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.catalog-item-name {
  font-weight: 800;
  font-size: 14.5px;
  color: var(--ink-900);
}

.catalog-item-sub {
  font-size: 12px;
  color: var(--ink-500);
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.stage-card {
  background: var(--bg-card);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-lg);
  padding: 20px;
  box-shadow: var(--shadow-md);
}

.stage-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 16px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--line-soft);
}

.stage-title-group h3 {
  margin: 0;
  font-family: var(--font-display);
  font-size: 22px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.stage-title-group p {
  margin: 4px 0 0;
  font-size: 13.5px;
  color: var(--ink-500);
}

/* Course Simulator Inside Stage */
.course-sim-layout {
  display: grid;
  grid-template-columns: minmax(0, 1.2fr) minmax(280px, 0.9fr);
  gap: 20px;
  align-items: start;
}

@media (max-width: 1180px) {
  .course-sim-layout {
    grid-template-columns: 1fr;
  }
}

.round-dots {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 12px 0;
}

.round-dot {
  width: 28px;
  height: 28px;
  border-radius: 8px;
  border: 1.5px solid var(--line-strong);
  background: var(--bg-elevated);
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 700;
  color: var(--ink-700);
}

.round-dot.current {
  background: var(--ink-900);
  border-color: var(--ink-900);
  color: #fff;
}

.round-dot.solved {
  background: var(--sage-soft);
  border-color: var(--sage);
  color: var(--sage);
}

.course-subtitle-bar {
  margin-top: 10px;
  background: linear-gradient(135deg, #fffcf5 0%, #f8efe0 100%);
  border: 1.5px solid var(--line-strong);
  border-left: 4px solid var(--accent);
  border-radius: 14px;
  padding: 10px 14px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  box-shadow: var(--shadow-sm);
}

.course-subtitle-bar.collapsed {
  background: var(--sage-soft);
  border-color: var(--sage);
  border-left: 4px solid var(--sage);
}

.course-subtitle-text {
  font-size: 15px;
  font-weight: 800;
  color: var(--ink-900);
  margin-top: 2px;
}

.course-prompt-banner {
  background: var(--bg-card-alt);
  border: 1px solid var(--line-soft);
  border-radius: 14px;
  padding: 12px 14px;
  margin-bottom: 12px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.course-options-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.course-option-card {
  border: 2px solid var(--line-strong);
  background: var(--bg-elevated);
  border-radius: 16px;
  padding: 10px 14px;
  display: flex;
  align-items: center;
  gap: 14px;
  text-align: left;
  transition: all 0.14s ease;
}

.course-option-card:hover {
  border-color: var(--ink-900);
  transform: translateX(2px);
}

.course-option-card.dial-focused {
  border-color: var(--ink-900);
  box-shadow: 3px 3px 0 var(--ink-900);
  background: #fffcf4;
}

.course-option-card.answered-correct {
  border-color: var(--sage);
  background: var(--sage-soft);
}

.course-option-card.answered-retry {
  border-color: var(--gold);
  background: var(--gold-soft);
}

.option-thumb {
  width: 68px;
  height: 68px;
  border-radius: 12px;
  border: 1px solid var(--line-soft);
  background: var(--epd-paper);
  object-fit: contain;
  image-rendering: crisp-edges;
  flex-shrink: 0;
}

.option-key-pill {
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 800;
  width: 26px;
  height: 26px;
  border-radius: 8px;
  background: var(--bg-desk-deep);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.course-feedback-toast {
  margin-top: 12px;
  padding: 12px 15px;
  border-radius: 14px;
  font-weight: 700;
  font-size: 14px;
  display: none;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.course-feedback-toast.visible {
  display: flex;
}

.course-feedback-toast.good {
  background: var(--sage-soft);
  border: 1.5px solid var(--sage);
  color: var(--sage);
}

.course-feedback-toast.gentle {
  background: var(--gold-soft);
  border: 1.5px solid var(--gold);
  color: #7c5605;
}

.slots-audition-strip {
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px dashed var(--line-strong);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 7px;
}

/* Book Reader Inside Stage */
.book-reader-layout {
  display: grid;
  grid-template-columns: minmax(0, 1.25fr) minmax(290px, 0.85fr);
  gap: 20px;
  align-items: start;
}

@media (max-width: 1180px) {
  .book-reader-layout {
    grid-template-columns: 1fr;
  }
}

.narration-box {
  background: var(--bg-card-alt);
  border: 1px solid var(--line-strong);
  border-radius: 16px;
  padding: 16px;
}

.narration-page-indicator {
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--ink-500);
  margin-bottom: 6px;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.narration-text {
  font-size: 17px;
  line-height: 1.65;
  font-weight: 600;
  color: var(--ink-900);
  margin: 0 0 12px;
}

.kpb4-action-panel {
  margin-top: 14px;
  background: linear-gradient(135deg, #fff6ec 0%, #fde9d9 100%);
  border: 2px solid var(--accent);
  border-radius: 18px;
  padding: 15px;
  box-shadow: 0 6px 18px rgba(212, 88, 52, 0.12);
}

.kpb4-action-panel h4 {
  margin: 0 0 6px;
  color: var(--accent);
  font-size: 15.5px;
  display: flex;
  align-items: center;
  gap: 6px;
}

.kpb4-sim-btn {
  width: 100%;
  border: none;
  background: var(--accent);
  color: #fff;
  font-size: 15px;
  font-weight: 800;
  padding: 12px 16px;
  border-radius: 13px;
  box-shadow: 0 4px 12px rgba(212, 88, 52, 0.28);
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  margin-top: 8px;
  transition: transform 0.12s ease, background 0.15s ease;
}

.kpb4-sim-btn:hover {
  background: var(--accent-hover);
  transform: translateY(-1px);
}

.branch-panel, .book-quiz-panel {
  margin-top: 14px;
  background: var(--bg-elevated);
  border: 1.5px solid var(--sky);
  border-radius: 16px;
  padding: 14px;
}

.branch-options-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(130px, 1fr));
  gap: 10px;
  margin-top: 10px;
}

.branch-opt-btn {
  border: 1.5px solid var(--line-strong);
  background: var(--bg-card);
  border-radius: 13px;
  padding: 10px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  text-align: center;
  font-weight: 700;
  transition: all 0.14s ease;
}

.branch-opt-btn:hover {
  border-color: var(--sky);
  background: var(--sky-soft);
}

.branch-opt-btn img {
  width: 56px;
  height: 56px;
  object-fit: contain;
  image-rendering: crisp-edges;
}

/* ---------------- Tab 5: Voice Audition Table ---------------- */
.voice-toolbar {
  background: var(--bg-card);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-md);
  padding: 14px 18px;
  margin-bottom: 14px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.voice-table-wrap {
  background: var(--bg-card);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-lg);
  overflow: hidden;
  box-shadow: var(--shadow-sm);
}

.voice-table {
  width: 100%;
  border-collapse: collapse;
  text-align: left;
}

.voice-table th {
  background: var(--bg-desk-deep);
  color: var(--ink-700);
  font-size: 12.5px;
  font-weight: 800;
  padding: 11px 14px;
  border-bottom: 1px solid var(--line-strong);
}

.voice-table td {
  padding: 11px 14px;
  border-bottom: 1px solid var(--line-soft);
  vertical-align: middle;
  font-size: 14px;
}

.voice-table tr:last-child td {
  border-bottom: none;
}

.voice-table tr:hover td {
  background: rgba(255, 255, 255, 0.7);
}

.voice-table tr.playing-row td {
  background: var(--accent-soft);
}

@media (max-width: 820px) {
  .voice-table thead {
    display: none;
  }
  .voice-table, .voice-table tbody, .voice-table tr, .voice-table td {
    display: block;
    width: 100%;
  }
  .voice-table tr {
    padding: 10px 0;
    border-bottom: 1px solid var(--line-strong);
  }
  .voice-table td {
    border: none;
    padding: 4px 14px;
  }
}

/* ---------------- Floating Bottom Audio Deck ---------------- */
.audio-dock {
  position: fixed;
  left: 50%;
  bottom: 14px;
  transform: translateX(-50%);
  z-index: 60;
  width: min(920px, calc(100vw - 24px));
  background: rgba(27, 36, 32, 0.95);
  color: #f8f4ec;
  border: 1px solid rgba(255, 255, 255, 0.16);
  border-radius: 999px;
  padding: 9px 18px;
  box-shadow: var(--shadow-lg);
  display: flex;
  align-items: center;
  gap: 14px;
  backdrop-filter: blur(10px);
}

.dock-play-btn {
  width: 38px;
  height: 38px;
  border-radius: 50%;
  border: none;
  background: var(--accent);
  color: #fff;
  font-size: 15px;
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.dock-info {
  flex: 1;
  min-width: 0;
}

.dock-title {
  font-size: 13px;
  font-weight: 700;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.dock-sub {
  font-size: 11.5px;
  color: #c8d2cc;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.dock-progress {
  width: 130px;
  accent-color: var(--accent);
}

@media (max-width: 680px) {
  .dock-progress {
    display: none;
  }
}

.dock-mini-btn {
  border: 1px solid rgba(255, 255, 255, 0.24);
  background: transparent;
  color: #fff;
  border-radius: 999px;
  padding: 4px 10px;
  font-size: 12px;
}

/* ---------------- Full-Screen HD Lightbox Modal ---------------- */
.lightbox-backdrop {
  position: fixed;
  inset: 0;
  z-index: 100;
  background: rgba(20, 25, 23, 0.86);
  backdrop-filter: blur(6px);
  display: none;
  align-items: center;
  justify-content: center;
  padding: 20px;
}

.lightbox-backdrop.open {
  display: flex;
}

.lightbox-dialog {
  background: var(--bg-card);
  border-radius: var(--radius-lg);
  max-width: 1160px;
  width: 100%;
  max-height: 94vh;
  overflow-y: auto;
  padding: 20px 24px;
  box-shadow: var(--shadow-lg);
}

.lightbox-top {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 14px;
}

.lightbox-stage {
  display: flex;
  justify-content: center;
  align-items: center;
  background: var(--bg-desk-deep);
  border-radius: 16px;
  padding: 18px;
  overflow: auto;
}

.lightbox-stage .epd-device {
  width: min(860px, 100%);
}

.lightbox-stage.zoom-2x .epd-device {
  width: 1600px;
  max-width: none;
}

.empty-state {
  text-align: center;
  padding: 48px 20px;
  background: var(--bg-card);
  border: 1px dashed var(--line-strong);
  border-radius: var(--radius-lg);
  color: var(--ink-500);
}
"""


JS_APP = r"""
(function () {
  "use strict";

  function parsePortalData() {
    var el = document.getElementById("portal-data");
    if (el && el.textContent && el.textContent.trim()) {
      try {
        return JSON.parse(el.textContent);
      } catch (err) {
        console.error("Failed to parse embedded portal-data:", err);
      }
    }
    return null;
  }

  var DATA = parsePortalData() || {
    meta: {},
    stats: {},
    screens: [],
    synth: { melodies: [], rhythms: [], instruments: [], guide_tones: [] },
    courses: [],
    books: [],
    voices: []
  };

  var STATE = {
    activeTab: "screens",
    query: "",
    frameMode: "bezel",
    safeZone: false,
    tab1Cat: "all",
    tab2Cat: "all",
    courseIdx: 0,
    roundIdx: 0,
    optionFocus: 0,
    courseSubtitles: true,
    roundSolved: {},
    roundTries: 0,
    bookFilter: "all",
    bookIdx: 0,
    pageIdx: 0,
    pageRevealed: false,
    pageShowBefore: false,
    pageMono: false,
    autoNarrate: true,
    branchStack: [],
    voiceCat: "all",
    voiceTemp: "all",
    voicePageLimit: 250,
    checkedVoices: loadCheckedVoices(),
    lightboxList: [],
    lightboxIdx: -1,
    lightboxZoom2x: false
  };

  function loadCheckedVoices() {
    try {
      var raw = localStorage.getItem("tuantuan_v10_checked_voices");
      return raw ? JSON.parse(raw) : {};
    } catch (_e) {
      return {};
    }
  }

  function saveCheckedVoices() {
    try {
      localStorage.setItem("tuantuan_v10_checked_voices", JSON.stringify(STATE.checkedVoices));
    } catch (_e) {}
  }

  function esc(str) {
    if (str === null || str === undefined) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function encodePath(relPath) {
    if (!relPath) return "";
    return String(relPath)
      .split("/")
      .map(function (seg) { return encodeURIComponent(seg); })
      .join("/");
  }

  function matchesQuery(textFields, q) {
    if (!q) return true;
    var needle = q.toLowerCase();
    for (var i = 0; i < textFields.length; i++) {
      var val = textFields[i];
      if (val && String(val).toLowerCase().indexOf(needle) !== -1) {
        return true;
      }
    }
    return false;
  }

  /* ---------------- Unified Single-Owner Audio Player + Queue ---------------- */
  var audioEl = new Audio();
  audioEl.preload = "none";
  var currentClipUrl = "";
  var currentQueue = [];
  var queueIdx = -1;
  var queueTimer = null;
  var playbackRate = 1.0;

  function clearQueueTimer() {
    if (queueTimer) {
      clearTimeout(queueTimer);
      queueTimer = null;
    }
  }

  function updatePlayingHighlights() {
    var btns = document.querySelectorAll("[data-audio-src]");
    for (var i = 0; i < btns.length; i++) {
      var b = btns[i];
      var isAct = currentClipUrl && b.getAttribute("data-audio-src") === currentClipUrl && !audioEl.paused;
      b.classList.toggle("is-playing", Boolean(isAct));
    }
    var rows = document.querySelectorAll("tr[data-voice-src]");
    for (var j = 0; j < rows.length; j++) {
      var r = rows[j];
      var rowAct = currentClipUrl && r.getAttribute("data-voice-src") === currentClipUrl && !audioEl.paused;
      r.classList.toggle("playing-row", Boolean(rowAct));
    }
  }

  function setDockStatus(title, sub) {
    var tEl = document.getElementById("dock-title");
    var sEl = document.getElementById("dock-sub");
    if (tEl) tEl.textContent = title || "点击任意画面提示音、儿歌、课程题目或语音行即可试听";
    if (sEl) sEl.textContent = sub || "单声道无重叠点播 · 支持本地 file:// 与 HTTP 直接播放";
  }

  function playSingle(relPath, title, subtitle, keepQueue) {
    if (!keepQueue) {
      clearQueueTimer();
      currentQueue = [];
      queueIdx = -1;
      updateSeqButtons();
    }
    if (!relPath) {
      playSoftChime();
      setDockStatus(title || "内置轻柔提示音", subtitle || "WebAudio 双音节模拟合成音");
      return;
    }
    var encoded = encodePath(relPath);
    if (currentClipUrl === relPath && !audioEl.paused) {
      audioEl.pause();
      updateDockPlayIcon();
      updatePlayingHighlights();
      return;
    }
    currentClipUrl = relPath;
    audioEl.src = encoded;
    audioEl.playbackRate = playbackRate;
    setDockStatus(title || relPath, subtitle || relPath);
    var playPromise = audioEl.play();
    if (playPromise && typeof playPromise.catch === "function") {
      playPromise.catch(function (err) {
        setDockStatus("音频加载提示：" + (title || relPath), "请点击播放键重试 (" + err.message + ")");
        updateDockPlayIcon();
        updatePlayingHighlights();
      });
    }
    updateDockPlayIcon();
    updatePlayingHighlights();
  }

  function startQueue(items, groupLabel) {
    clearQueueTimer();
    if (!items || !items.length) return;
    currentQueue = items.slice();
    queueIdx = 0;
    updateSeqButtons();
    playQueueItem(groupLabel);
  }

  function playQueueItem(groupLabel) {
    if (queueIdx < 0 || queueIdx >= currentQueue.length) {
      stopAudioAll();
      return;
    }
    var item = currentQueue[queueIdx];
    var prefix = "[" + (queueIdx + 1) + "/" + currentQueue.length + "] ";
    playSingle(item.audio, prefix + (item.title || "连播试听"), item.subtitle || groupLabel || "", true);
    var activeRow = document.querySelector('tr[data-voice-key="' + item.domKey + '"]');
    if (activeRow && typeof activeRow.scrollIntoView === "function") {
      activeRow.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }

  function stopAudioAll() {
    clearQueueTimer();
    currentQueue = [];
    queueIdx = -1;
    audioEl.pause();
    currentClipUrl = "";
    updateDockPlayIcon();
    updatePlayingHighlights();
    updateSeqButtons();
  }

  function updateDockPlayIcon() {
    var btn = document.getElementById("dock-play-toggle");
    if (!btn) return;
    btn.textContent = (!audioEl.paused && currentClipUrl) ? "⏸" : "▶";
  }

  function updateSeqButtons() {
    var stopBtn = document.getElementById("dock-stop-queue");
    if (stopBtn) {
      stopBtn.style.display = currentQueue.length > 0 ? "inline-block" : "none";
    }
  }

  audioEl.addEventListener("play", function () {
    updateDockPlayIcon();
    updatePlayingHighlights();
  });

  audioEl.addEventListener("pause", function () {
    updateDockPlayIcon();
    updatePlayingHighlights();
  });

  audioEl.addEventListener("timeupdate", function () {
    var prog = document.getElementById("dock-progress");
    if (prog && audioEl.duration && isFinite(audioEl.duration)) {
      prog.value = String(Math.round((audioEl.currentTime / audioEl.duration) * 100));
    }
  });

  audioEl.addEventListener("ended", function () {
    updateDockPlayIcon();
    updatePlayingHighlights();
    if (currentQueue.length > 0 && queueIdx >= 0) {
      queueIdx += 1;
      if (queueIdx < currentQueue.length) {
        queueTimer = setTimeout(function () {
          playQueueItem("连播试听中");
        }, 420);
      } else {
        currentQueue = [];
        queueIdx = -1;
        setDockStatus("本组连播试听已完成", "共播放完毕");
        updateSeqButtons();
      }
    }
  });

  function playSoftChime() {
    try {
      var AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return;
      var ctx = new AudioCtx();
      var now = ctx.currentTime;
      [523.25, 659.25].forEach(function (freq, idx) {
        var osc = ctx.createOscillator();
        var gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.value = freq;
        gain.gain.setValueAtTime(0.001, now + idx * 0.13);
        gain.gain.exponentialRampToValueAtTime(0.12, now + idx * 0.13 + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.001, now + idx * 0.13 + 0.14);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now + idx * 0.13);
        osc.stop(now + idx * 0.13 + 0.15);
      });
    } catch (_e) {}
  }

  /* ---------------- Reusable Waveshare 3.97" Bezel Component ---------------- */
  function renderEpdFrame(opts) {
    var imgSrc = opts.image ? encodePath(opts.image) : "";
    var alt = esc(opts.alt || "800x480 EPD");
    var compactClass = opts.compact ? " compact" : "";
    var extraClass = opts.extraClass ? " " + opts.extraClass : "";
    var idAttr = opts.id ? ' id="' + esc(opts.id) + '"' : "";
    var upAct = opts.onUp ? ' data-hw-action="' + esc(opts.onUp) + '"' : "";
    var okAct = opts.onOk ? ' data-hw-action="' + esc(opts.onOk) + '"' : "";
    var dnAct = opts.onDown ? ' data-hw-action="' + esc(opts.onDown) + '"' : "";
    var backAct = opts.onBack ? ' data-hw-action="' + esc(opts.onBack) + '"' : "";

    return (
      '<div class="epd-device' + compactClass + extraClass + '"' + idAttr + '>' +
        '<div class="epd-top-silk">' +
          '<span class="epd-mic-dot">MIC · TUANTUAN EPD</span>' +
          '<span>WAVESHARE 3.97" · 800×480</span>' +
        '</div>' +
        '<div class="epd-screen-well">' +
          (imgSrc
            ? '<img class="epd-bitmap" src="' + imgSrc + '" alt="' + alt + '" loading="lazy">'
            : '<div style="display:grid;place-items:center;height:100%;color:#666;font-size:13px;">暂无图像</div>') +
          '<div class="epd-safezone-overlay">' +
            '<div class="sz-corner sz-tl">SAFE TL</div>' +
            '<div class="sz-corner sz-tr">SAFE TR</div>' +
            '<div class="sz-corner sz-bl">SAFE BL</div>' +
            '<div class="sz-corner sz-br">SAFE BR</div>' +
          '</div>' +
        '</div>' +
        '<div class="epd-rail" aria-label="微雪右侧三向拨轮与按键示意">' +
          '<div class="rocker-group" title="右侧三向拨轮：上下拨动选择 · 短按进入/确定 · 长按返回">' +
            '<button type="button" class="hw-btn" title="拨轮上拨 (↑)"' + upAct + '>▲</button>' +
            '<button type="button" class="hw-btn" title="拨轮短按确定 (Enter)"' + okAct + '>●</button>' +
            '<button type="button" class="hw-btn" title="拨轮下拨 (↓)"' + dnAct + '>▼</button>' +
          '</div>' +
          '<button type="button" class="hw-btn hw-side" title="长按拨轮返回 / BOOT 侧键说话"' + backAct + '>↩</button>' +
          '<button type="button" class="hw-btn hw-side hw-pwr" title="PWR 电源键示意">PWR</button>' +
        '</div>' +
      '</div>'
    );
  }

  /* ---------------- Top Stats & Search Hit Badges ---------------- */
  function renderHeaderStats() {
    var st = DATA.stats || {};
    var synthTotal =
      ((DATA.synth && DATA.synth.melodies) ? DATA.synth.melodies.length : 0) +
      ((DATA.synth && DATA.synth.rhythms) ? DATA.synth.rhythms.length : 0) +
      ((DATA.synth && DATA.synth.instruments) ? DATA.synth.instruments.length : 0) +
      ((DATA.synth && DATA.synth.guide_tones) ? DATA.synth.guide_tones.length : 0);

    var screenCount = st.total_screens || DATA.screens.length;
    var gameCount = st.total_games || 31;
    var courseCount = st.total_courses || DATA.courses.length;
    var bookCount = st.total_books || DATA.books.length;
    var audioCount = st.total_wav_files || (DATA.voices.length + synthTotal);

    var strip = document.getElementById("stats-strip");
    if (!strip) return;
    strip.innerHTML =
      statTileHtml("screens", "🖼️", screenCount, "全景 C++ 固件画面 (800×480)", "s-screens") +
      statTileHtml("games", "🎮", gameCount, "内置游戏 & " + synthTotal + " 段合成音乐/节奏", "s-games") +
      statTileHtml("courses", "🎓", courseCount, "门 KPG1 启蒙课程 (" + (st.total_course_rounds || 0) + " 题)", "s-courses") +
      statTileHtml("books", "📖", bookCount, "本原创与 KPB2 v4 互动绘本", "s-books") +
      statTileHtml("voices", "🔊", audioCount, "段语音与音效 WAV 可点播", "s-voices");

    setBadgeText("badge-count-screens", screenCount);
    setBadgeText("badge-count-games", getGameScreens().length + "+" + synthTotal);
    setBadgeText("badge-count-courses", courseCount);
    setBadgeText("badge-count-books", bookCount);
    setBadgeText("badge-count-voices", DATA.voices.length);
  }

  function statTileHtml(targetTab, icon, value, label, colorCls) {
    return (
      '<button type="button" class="stat-tile" data-goto-tab="' + targetTab + '">' +
        '<div class="stat-icon ' + colorCls + '">' + icon + '</div>' +
        '<div class="stat-meta">' +
          '<div class="stat-value">' + esc(value) + '</div>' +
          '<div class="stat-label">' + esc(label) + '</div>' +
        '</div>' +
      '</button>'
    );
  }

  function setBadgeText(id, val) {
    var el = document.getElementById(id);
    if (el) el.textContent = String(val);
  }

  function updateGlobalSearchBadges() {
    var q = STATE.query.trim();
    var hits = {
      screens: q ? DATA.screens.filter(function (s) { return screenMatches(s, q); }).length : 0,
      games: q ? (getGameScreens().filter(function (s) { return screenMatches(s, q); }).length + countSynthMatches(q)) : 0,
      courses: q ? DATA.courses.filter(function (c) { return courseMatches(c, q); }).length : 0,
      books: q ? DATA.books.filter(function (b) { return bookMatches(b, q); }).length : 0,
      voices: q ? DATA.voices.filter(function (v) { return voiceMatches(v, q); }).length : 0
    };
    ["screens", "games", "courses", "books", "voices"].forEach(function (tab) {
      var el = document.getElementById("hit-badge-" + tab);
      if (!el) return;
      if (q && hits[tab] > 0) {
        el.textContent = hits[tab] + " 匹配";
        el.classList.add("has-hits");
      } else {
        el.textContent = "";
        el.classList.remove("has-hits");
      }
    });
  }

  function screenMatches(s, q) {
    return matchesQuery([s.id, s.title_zh, s.subtitle_zh, s.guide_tip_zh, s.category_label, s.rule_text, s.guide_voice_text], q);
  }

  function countSynthMatches(q) {
    var all = []
      .concat(DATA.synth.melodies || [])
      .concat(DATA.synth.rhythms || [])
      .concat(DATA.synth.instruments || []);
    return all.filter(function (t) {
      return matchesQuery([t.id, t.title_zh, t.subtitle_zh], q);
    }).length;
  }

  function courseMatches(c, q) {
    var roundTexts = (c.rounds || []).map(function (r) { return r.prompt_text; }).join(" ");
    return matchesQuery([c.id, c.content_id, c.title_zh, c.subtitle_zh, c.intro_text, roundTexts], q);
  }

  function bookMatches(b, q) {
    var pageTexts = (b.pages || []).map(function (p) { return p.text; }).join(" ");
    return matchesQuery([b.id, b.content_id, b.title_zh, (b.tags || []).join(" "), b.note, pageTexts], q);
  }

  function voiceMatches(v, q) {
    return matchesQuery([v.id, v.slug, v.category_zh, v.temperament_zh, v.when_zh, v.text], q);
  }

  /* ---------------- TAB 1: Firmware Panorama & Action Guides ---------------- */
  var TAB1_GROUPS = [
    { key: "all", label: "全部固件画面" },
    { key: "guide", label: "🧭 操作引导与防卡壳角标（12 类特写）" },
    { key: "home", label: "🐣 首页成长与心愿装扮" },
    { key: "care", label: "🛁 照顾 · 周日 7×4 回顾 · 25 贴纸相册 · 睡前仪式" },
    { key: "parent", label: "🔐 家长菜单 3 页" },
    { key: "game", label: "🎮 游戏与音乐画面" }
  ];

  var ACTION_HINTS_12 = [
    ["210", "DialSelectPress", "上下选 + 短按确定"],
    ["211", "DialPressHoldBack", "选卡 + 短按进入 + 长按返回"],
    ["212", "BootTalk", "按侧边小圆键说话"],
    ["213", "HoldDialRecord", "按住中间录音、松开播放"],
    ["214", "PressToStart", "短按一下开始沙漏 / 翻页"],
    ["215", "TiltBoard", "左右 / 四向歪一歪"],
    ["216", "ShakeGentle", "轻轻摇一摇"],
    ["217", "FlipFaceDown", "翻过来趴下"],
    ["218", "FlipFaceUp", "翻回来正面朝上"],
    ["219", "MicBlow", "对着小孔轻轻吹气"],
    ["220", "MicClap", "跟着节奏拍拍小手"],
    ["None", "SafeZoneGuard", "安全区静默不打扰（零侵入四角状态栏）"]
  ];

  function renderTab1() {
    var container = document.getElementById("panel-screens");
    if (!container) return;
    var q = STATE.query.trim();

    var counts = { all: 0, guide: 0, home: 0, care: 0, parent: 0, game: 0 };
    DATA.screens.forEach(function (s) {
      if (!screenMatches(s, q)) return;
      counts.all += 1;
      if (counts[s.tab1_group] !== undefined) counts[s.tab1_group] += 1;
    });

    var filtered = DATA.screens.filter(function (s) {
      if (!screenMatches(s, q)) return false;
      if (STATE.tab1Cat === "all") return true;
      return s.tab1_group === STATE.tab1Cat;
    });

    var chipsHtml = TAB1_GROUPS.map(function (g) {
      var act = STATE.tab1Cat === g.key ? " active" : "";
      return (
        '<button type="button" class="filter-chip' + act + '" data-t1-cat="' + g.key + '">' +
          esc(g.label) + ' <span class="chip-num">(' + (counts[g.key] || 0) + ')</span>' +
        '</button>'
      );
    }).join("");

    var legendHtml = "";
    if (STATE.tab1Cat === "guide" || STATE.tab1Cat === "all") {
      legendHtml =
        '<div class="hint-legend-card">' +
          '<div class="hint-legend-header">' +
            '<h3>🧭 V10 全场景操作引导与防卡壳角标（12 项 ActionHint · 图标 ID 210..220 + 安全区守护）</h3>' +
            '<span class="badge badge-guide">首次进入引导 · 连续 2 次误触拨轮温和纠偏 · 10s 空闲提醒</span>' +
          '</div>' +
          '<div class="hint-pills-wrap">' +
            ACTION_HINTS_12.map(function (h) {
              return '<span class="hint-mini-pill"><code>#' + h[0] + '</code> ' + esc(h[2]) + '</span>';
            }).join("") +
          '</div>' +
        '</div>';
    }

    var cardsHtml = "";
    if (!filtered.length) {
      cardsHtml = '<div class="empty-state">没有找到匹配的固件画面，请尝试清空搜索词或切换上方分类筛选。</div>';
    } else {
      cardsHtml = '<div class="cards-grid">' + filtered.map(function (s, idx) {
        return renderScreenCard(s, idx, "tab1");
      }).join("") + '</div>';
    }

    container.innerHTML =
      '<div class="section-banner">' +
        '<div>' +
          '<h2>全景 C++ 固件真实渲染画面与操作引导检阅</h2>' +
          '<p>全部 800×480 像素图均由真实固件 C++ 引擎渲染导出；点击任意画面可打开全屏高清灯箱对比像素细节与四角安全区。</p>' +
        '</div>' +
        '<span class="badge badge-mono">当前显示 ' + filtered.length + ' / ' + DATA.screens.length + ' 张</span>' +
      '</div>' +
      '<div class="filter-bar">' + chipsHtml + '</div>' +
      legendHtml +
      cardsHtml;

    STATE.tab1Visible = filtered;
  }

  function badgeClassForGroup(grp) {
    if (grp === "guide") return "badge-guide";
    if (grp === "home") return "badge-home";
    if (grp === "care") return "badge-care";
    if (grp === "parent") return "badge-parent";
    return "badge-game";
  }

  function renderScreenCard(s, idx, listName) {
    var goldCls = (s.stars === 3) ? " gold-star-card" : "";
    var starStr = s.stars > 0 ? (" " + "★".repeat(s.stars) + "☆".repeat(Math.max(0, 3 - s.stars))) : "";
    var btns = [];

    if (s.rule_audio) {
      btns.push(
        '<button type="button" class="audio-btn primary-voice" data-audio-src="' + esc(s.rule_audio) +
        '" data-audio-title="' + esc(s.title_zh + " · 口头规则") +
        '" data-audio-sub="' + esc(s.rule_text || "") + '">🗣️ 试听中文口头规则</button>'
      );
    }
    if (s.guide_voice_audio) {
      btns.push(
        '<button type="button" class="audio-btn primary-voice" data-audio-src="' + esc(s.guide_voice_audio) +
        '" data-audio-title="' + esc(s.title_zh + " · 中文操作引导") +
        '" data-audio-sub="' + esc(s.guide_voice_text || "") + '">🗣️ 中文引导语音</button>'
      );
    }
    if (s.audio) {
      var lbl = (s.rule_audio || s.guide_voice_audio) ? "🔔 合成提示音/音效" : "🔊 试听关联提示音";
      btns.push(
        '<button type="button" class="audio-btn" data-audio-src="' + esc(s.audio) +
        '" data-audio-title="' + esc(s.title_zh) +
        '" data-audio-sub="' + esc(s.guide_tip_zh || s.subtitle_zh || "") + '">' + lbl + '</button>'
      );
    }

    var quoteHtml = "";
    if (listName === "tab2" && s.rule_text) {
      quoteHtml = '<div class="rule-quote-box"><strong>口头规则：</strong>“' + esc(s.rule_text) + '”</div>';
    } else if (s.guide_voice_text && s.tab1_group === "guide") {
      quoteHtml = '<div class="rule-quote-box"><strong>引导台词：</strong>“' + esc(s.guide_voice_text) + '”</div>';
    }

    return (
      '<article class="screen-card' + goldCls + '">' +
        '<div class="card-preview-trigger" data-open-lightbox="' + listName + '" data-lb-idx="' + idx + '">' +
          renderEpdFrame({ image: s.image, alt: s.title_zh, compact: true }) +
          '<span class="zoom-pill">⤢ 点击全屏放大检阅</span>' +
        '</div>' +
        '<div class="card-badges-row">' +
          '<span class="badge ' + badgeClassForGroup(s.tab1_group) + '">' + esc(s.category_label || s.tab1_group) + starStr + '</span>' +
          (s.is_v10_new ? '<span class="badge badge-new">V10 新增</span>' : '<span class="badge badge-mono">' + esc(s.id) + '</span>') +
        '</div>' +
        '<div>' +
          '<h3 class="card-title">' + esc(s.title_zh) + '</h3>' +
          (s.subtitle_zh ? '<p class="card-subtitle">' + esc(s.subtitle_zh) + '</p>' : '') +
        '</div>' +
        (s.guide_tip_zh
          ? '<div class="guide-tip-box"><strong>🕹️ 操作方式：</strong>' + esc(s.guide_tip_zh) + '</div>'
          : '') +
        quoteHtml +
        (btns.length ? '<div class="card-actions">' + btns.join("") + '</div>' : '') +
      '</article>'
    );
  }

  /* ---------------- TAB 2: Built-in Games & Synth Sound Jukebox ---------------- */
  var TAB2_GROUPS = [
    { key: "all", label: "全部游戏画面" },
    { key: "stars", label: "⭐ 0–3 星角标与满星双层金边" },
    { key: "v10_brain", label: "✨ V10 新增 8 款认知/数感/逻辑/情绪/安全" },
    { key: "rhythm_sound", label: "🥁 节奏乐队 · 声音猜猜看 · 体感游戏" },
    { key: "classic_expanded", label: "🧩 经典扩充题库 · 6 牌翻牌 · 6×5 大迷宫" }
  ];

  function getGameScreens() {
    var games = DATA.screens.filter(function (s) { return s.tab1_group === "game" || Boolean(s.tab2_group); });
    return games.length ? games : DATA.screens;
  }

  function renderJukeboxColumn(title, desc, tracks, groupKey) {
    var list = tracks || [];
    var q = STATE.query.trim();
    var shown = q ? list.filter(function (t) { return matchesQuery([t.id, t.title_zh, t.subtitle_zh], q); }) : list;

    return (
      '<section class="jukebox-column">' +
        '<div class="jukebox-head">' +
          '<div>' +
            '<h3>' + esc(title) + ' <span class="badge badge-mono">' + shown.length + '</span></h3>' +
            '<p>' + esc(desc) + '</p>' +
          '</div>' +
          (shown.length
            ? '<button type="button" class="audio-btn primary-voice" data-play-synth-group="' + groupKey + '">▶ 连播</button>'
            : '') +
        '</div>' +
        '<div class="track-list">' +
          shown.map(function (t, idx) {
            return (
              '<button type="button" class="track-chip" data-audio-src="' + esc(t.audio) +
              '" data-audio-title="' + esc(t.title_zh) +
              '" data-audio-sub="' + esc(t.subtitle_zh || title) + '">' +
                '<span class="t-idx">' + String(idx + 1).padStart(2, "0") + '</span>' +
                '<span class="t-name">♪ ' + esc(t.title_zh) + '</span>' +
              '</button>'
            );
          }).join("") +
        '</div>' +
      '</section>'
    );
  }

  function renderTab2() {
    var container = document.getElementById("panel-games");
    if (!container) return;
    var q = STATE.query.trim();
    var allGames = getGameScreens();

    var counts = { all: 0, stars: 0, v10_brain: 0, rhythm_sound: 0, classic_expanded: 0 };
    allGames.forEach(function (s) {
      if (!screenMatches(s, q)) return;
      counts.all += 1;
      if (s.tab2_group && counts[s.tab2_group] !== undefined) {
        counts[s.tab2_group] += 1;
      }
    });

    var filtered = allGames.filter(function (s) {
      if (!screenMatches(s, q)) return false;
      if (STATE.tab2Cat === "all") return true;
      return s.tab2_group === STATE.tab2Cat;
    });

    var chipsHtml = TAB2_GROUPS.map(function (g) {
      var act = STATE.tab2Cat === g.key ? " active" : "";
      return (
        '<button type="button" class="filter-chip' + act + '" data-t2-cat="' + g.key + '">' +
          esc(g.label) + ' <span class="chip-num">(' + (counts[g.key] || 0) + ')</span>' +
        '</button>'
      );
    }).join("");

    var jukeboxHtml =
      '<div class="jukebox-grid">' +
        renderJukeboxColumn("🎵 10 首公有领域合成儿歌", "固件 MelodySynth 离线音乐盒实时合成", DATA.synth.melodies, "melodies") +
        renderJukeboxColumn("🥁 节奏乐队 10 组鼓/沙锤节奏", "固件 PercussionSynth 递进打击乐示范", DATA.synth.rhythms, "rhythms") +
        renderJukeboxColumn("🎺 声音猜猜看 10 种乐器音色", "固件 InstrumentSynth 小小乐器离线音色", DATA.synth.instruments, "instruments") +
      '</div>';

    var cardsHtml = filtered.length
      ? '<div class="cards-grid">' + filtered.map(function (s, idx) { return renderScreenCard(s, idx, "tab2"); }).join("") + '</div>'
      : '<div class="empty-state">当前筛选下暂无匹配的游戏画面。</div>';

    container.innerHTML =
      '<div class="section-banner">' +
        '<div>' +
          '<h2>内置游戏大本营 & 固件合成儿歌 / 节奏 / 乐器点播台</h2>' +
          '<p>一键点播 10 首合成儿歌、10 组节奏型与 10 种乐器音色；点击下方游戏卡即可试听对应游戏的中文开局口头规则！</p>' +
        '</div>' +
        '<span class="badge badge-game">自动进阶 0–3 星 · 零扣星惩罚</span>' +
      '</div>' +
      jukeboxHtml +
      '<div class="filter-bar">' + chipsHtml + '</div>' +
      cardsHtml;

    STATE.tab2Visible = filtered;
  }

  /* ---------------- TAB 3: 9 KPG1 Interactive Course Simulator ---------------- */
  function renderTab3() {
    var container = document.getElementById("panel-courses");
    if (!container) return;
    var q = STATE.query.trim();
    var courses = DATA.courses.filter(function (c) { return courseMatches(c, q); });
    if (!courses.length) {
      container.innerHTML = '<div class="empty-state">未找到匹配的 KPG1 启蒙课程。</div>';
      return;
    }
    if (STATE.courseIdx >= courses.length) STATE.courseIdx = 0;
    var course = courses[STATE.courseIdx];
    var rounds = course.rounds || [];
    if (STATE.roundIdx >= rounds.length) STATE.roundIdx = 0;
    var round = rounds[STATE.roundIdx] || null;
    if (round && STATE.optionFocus >= (round.options || []).length) STATE.optionFocus = 0;

    var sidebarHtml = courses.map(function (c, idx) {
      var act = idx === STATE.courseIdx ? " active" : "";
      var solvedCount = countCourseSolved(c);
      return (
        '<button type="button" class="catalog-item-btn' + act + '" data-select-course="' + idx + '">' +
          '<div class="catalog-item-top">' +
            '<span class="catalog-item-name">' + esc(c.title_zh) + '</span>' +
            (c.is_new ? '<span class="badge badge-new">V10 新课</span>' : '<span class="badge badge-home">经典课</span>') +
          '</div>' +
          '<div class="catalog-item-sub">' +
            '<span>ID ' + esc(c.content_id || c.id) + '</span>' +
            '<span>· 共 ' + (c.rounds ? c.rounds.length : 0) + ' 题</span>' +
            (solvedCount > 0 ? '<span style="color:var(--sage);font-weight:700;">· 已答对 ' + solvedCount + ' 题</span>' : '') +
          '</div>' +
        '</button>'
      );
    }).join("");

    var roundDotsHtml = rounds.map(function (_r, rIdx) {
      var key = course.id + ":" + rIdx;
      var cls = "round-dot";
      if (rIdx === STATE.roundIdx) cls += " current";
      else if (STATE.roundSolved[key]) cls += " solved";
      return '<button type="button" class="' + cls + '" data-select-round="' + rIdx + '">' + (rIdx + 1) + '</button>';
    }).join("");

    var fb = course.feedback || {};
    var slotButtons = [
      ["correct", "👏 答对欢呼", fb.correct],
      ["retry", "🌱 温和重来", fb.retry],
      ["reveal", "💡 揭晓答案", fb.reveal],
      ["quit", "👋 退出反馈", fb.quit],
      ["clear", "🏆 课程通关", fb.clear]
    ].filter(function (s) { return s[2] && (s[2].audio || s[2].text); }).map(function (s) {
      return (
        '<button type="button" class="audio-btn" data-audio-src="' + esc(s[2].audio || "") +
        '" data-audio-title="' + esc(course.title_zh + " · " + s[1]) +
        '" data-audio-sub="' + esc(s[2].text || "") + '">' + s[1] + '</button>'
      );
    }).join("");

    var stageBody = "";
    if (round) {
      var showSub = Boolean(STATE.courseSubtitles);
      var optHtml = (round.options || []).map(function (opt, oIdx) {
        var focusCls = oIdx === STATE.optionFocus ? " dial-focused" : "";
        var statusCls = "";
        var rKey = course.id + ":" + STATE.roundIdx;
        if (STATE.roundSolved[rKey] && oIdx === round.answer_index) {
          statusCls = " answered-correct";
        }
        var optDisplayLabel = showSub
          ? (opt.label || ("选项 " + (oIdx + 1)))
          : ("纯图选项 " + ["A", "B", "C", "D"][oIdx] + "（盲测隐藏文字）");
        return (
          '<div class="course-option-card' + focusCls + statusCls + '" role="button" tabindex="0" data-pick-option="' + oIdx + '">' +
            '<span class="option-key-pill">' + ["A", "B", "C", "D"][oIdx] + '</span>' +
            (opt.image ? '<img class="option-thumb" src="' + encodePath(opt.image) + '" alt="' + esc(optDisplayLabel) + '">' : '') +
            '<div style="flex:1;min-width:0;">' +
              '<div style="font-weight:800;font-size:15.5px;">' + esc(optDisplayLabel) + '</div>' +
              '<div style="font-size:12px;color:var(--ink-500);">点击直接作答 · 键盘 ↑↓ 切换 / Enter 确认</div>' +
            '</div>' +
            (opt.audio
              ? '<button type="button" class="audio-btn" data-stop-prop="1" data-audio-src="' + esc(opt.audio) +
                '" data-audio-title="' + esc("选项语音：" + (showSub ? opt.label : ["A", "B", "C", "D"][oIdx])) +
                '" data-audio-sub="' + esc(course.title_zh) + '">🔊 听选项</button>'
              : '') +
          '</div>'
        );
      }).join("");

      var subtitleBarHtml = showSub
        ? (
            '<div id="course-subtitle-bar" class="course-subtitle-bar">' +
              '<div style="flex:1;min-width:200px;">' +
                '<div style="font-size:11.5px;color:var(--accent);font-weight:800;">🎙️ 语音题干字幕条（上方 800×480 墨水屏采用“主体大图标 + 边缘轻量家长陪学提示”构图）</div>' +
                '<div class="course-subtitle-text">“' + esc(round.prompt_text || "请看题图，选出正确的卡片吧！") + '”</div>' +
              '</div>' +
              '<div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;">' +
                (round.prompt_audio
                  ? '<button type="button" class="audio-btn primary-voice" data-audio-src="' + esc(round.prompt_audio) +
                    '" data-audio-title="' + esc(course.title_zh + " · 第" + (STATE.roundIdx + 1) + "题") +
                    '" data-audio-sub="' + esc(round.prompt_text || "") + '">🔊 听题干</button>'
                  : '') +
                '<button type="button" class="audio-btn" id="btn-toggle-course-subtitle" data-toggle-course-subtitle="1" aria-pressed="true">🙈 折叠字幕（真机无字盲测）</button>' +
              '</div>' +
            '</div>'
          )
        : (
            '<div id="course-subtitle-bar" class="course-subtitle-bar collapsed">' +
              '<div style="flex:1;min-width:200px;">' +
                '<div style="font-size:12.5px;color:var(--sage);font-weight:800;">👁️ 真机纯图标盲测模式：已隐藏全部台词汉字，请单看墨水屏线索图标 + 听语音检验低幼可懂度！</div>' +
              '</div>' +
              '<div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;">' +
                (round.prompt_audio
                  ? '<button type="button" class="audio-btn primary-voice" data-audio-src="' + esc(round.prompt_audio) +
                    '" data-audio-title="' + esc(course.title_zh + " · 第" + (STATE.roundIdx + 1) + "题") +
                    '" data-audio-sub="真机纯图标盲测中">🔊 听题干语音</button>'
                  : '') +
                '<button type="button" class="audio-btn" id="btn-toggle-course-subtitle" data-toggle-course-subtitle="1" aria-pressed="false">🎙️ 展开语音题干字幕条</button>' +
              '</div>' +
            '</div>'
          );

      stageBody =
        '<div class="course-sim-layout">' +
          '<div>' +
            renderEpdFrame({
              id: "course-epd-frame",
              image: round.prompt_image,
              alt: showSub ? (round.prompt_text || course.title_zh) : (course.title_zh + " 纯图标真机画面"),
              onUp: "course-up",
              onOk: "course-ok",
              onDown: "course-down",
              onBack: "course-prev-round"
            }) +
            subtitleBarHtml +
            '<div class="round-dots">' + roundDotsHtml + '</div>' +
          '</div>' +
          '<div>' +
            '<div class="course-prompt-banner">' +
              '<div>' +
                '<div style="font-size:12px;color:var(--ink-500);font-weight:700;">第 ' + (STATE.roundIdx + 1) + ' / ' + rounds.length + ' 题 · ' + (showSub ? "配音台词对照" : "真机无字盲测中") + '</div>' +
                '<div style="font-size:16px;font-weight:800;margin-top:2px;">' +
                  esc(showSub ? (round.prompt_text || "请看左边题图，选出正确的卡片吧！") : "（台词字幕已折叠 — 请听语音并观察左侧墨水屏纯图标作答）") +
                '</div>' +
              '</div>' +
              (round.prompt_audio
                ? '<button type="button" class="audio-btn primary-voice" data-audio-src="' + esc(round.prompt_audio) +
                  '" data-audio-title="' + esc(course.title_zh + " · 第" + (STATE.roundIdx + 1) + "题") +
                  '" data-audio-sub="' + esc(showSub ? (round.prompt_text || "") : "真机纯图标盲测") + '">🔊 读题干</button>'
                : '') +
            '</div>' +
            '<div class="course-options-list">' + optHtml + '</div>' +
            '<div id="course-feedback-toast" class="course-feedback-toast"></div>' +
            '<div style="display:flex;justify-content:space-between;margin-top:14px;gap:8px;">' +
              '<button type="button" class="audio-btn" data-course-nav="-1">← 上一题</button>' +
              '<button type="button" class="audio-btn" data-course-nav="1">下一题 →</button>' +
            '</div>' +
          '</div>' +
        '</div>';
    }

    container.innerHTML =
      '<div class="studio-split">' +
        '<aside class="catalog-sidebar" aria-label="9 门 KPG1 启蒙课程列表">' +
          '<div class="sidebar-title"><span>🎓 9 门 KPG1 启蒙课程</span><span>' + courses.length + ' 门</span></div>' +
          sidebarHtml +
        '</aside>' +
        '<section class="stage-card">' +
          '<div class="stage-toolbar">' +
            '<div class="stage-title-group">' +
              '<h3>' +
                esc(course.title_zh) +
                (course.is_new ? ' <span class="badge badge-new">V10 新增课程</span>' : ' <span class="badge badge-home">首批经典课</span>') +
              '</h3>' +
              '<p>' + esc(course.intro_text || course.subtitle_zh || "鼠标点击选项卡，或用键盘 ↑↓ / Enter（及右侧仿真拨轮按钮）答题体验！") + '</p>' +
            '</div>' +
            '<div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">' +
              '<div class="segmented-toggle" role="group" aria-label="真机纯图标与辅助字幕双模切换">' +
                '<button type="button" class="' + (!STATE.courseSubtitles ? "active" : "") + '" data-set-course-sub="0">👁️ 真机纯图标盲测</button>' +
                '<button type="button" class="' + (STATE.courseSubtitles ? "active" : "") + '" data-set-course-sub="1">🎙️ 字幕辅助对照</button>' +
              '</div>' +
              (course.intro_audio
                ? '<button type="button" class="audio-btn primary-voice" data-audio-src="' + esc(course.intro_audio) +
                  '" data-audio-title="' + esc(course.title_zh + " · 开场引导") +
                  '" data-audio-sub="' + esc(course.intro_text || "") + '">🎬 播放开场引导</button>'
                : '') +
              '<button type="button" class="audio-btn" id="btn-reset-course">🔄 重置进度</button>' +
            '</div>' +
          '</div>' +
          stageBody +
          (slotButtons
            ? '<div class="slots-audition-strip"><span style="font-size:12px;color:var(--ink-500);font-weight:700;">5 槽结算反馈语音直通试听：</span>' + slotButtons + '</div>'
            : '') +
        '</section>' +
      '</div>';

    STATE.visibleCourses = courses;
  }

  function countCourseSolved(c) {
    var n = 0;
    (c.rounds || []).forEach(function (_r, idx) {
      if (STATE.roundSolved[c.id + ":" + idx]) n += 1;
    });
    return n;
  }

  function answerCourseOption(optIdx) {
    var courses = STATE.visibleCourses || DATA.courses;
    var course = courses[STATE.courseIdx];
    if (!course) return;
    var rounds = course.rounds || [];
    var round = rounds[STATE.roundIdx];
    if (!round) return;

    STATE.optionFocus = optIdx;
    var isCorrect = (optIdx === round.answer_index);
    var fb = course.feedback || {};
    var toast = document.getElementById("course-feedback-toast");
    var rKey = course.id + ":" + STATE.roundIdx;

    if (isCorrect) {
      STATE.roundSolved[rKey] = true;
      STATE.roundTries = 0;
      var allDone = countCourseSolved(course) >= rounds.length;
      if (allDone && fb.clear && fb.clear.audio) {
        playSingle(fb.clear.audio, course.title_zh + " · 课程通关！", fb.clear.text || "恭喜完成全部题目！");
      } else if (fb.correct && fb.correct.audio) {
        playSingle(fb.correct.audio, course.title_zh + " · 答对啦！", fb.correct.text || "真棒！");
      } else {
        playSoftChime();
      }
      renderTab3();
      var toastAfter = document.getElementById("course-feedback-toast");
      if (toastAfter) {
        toastAfter.className = "course-feedback-toast visible good";
        toastAfter.innerHTML =
          '<span>' + (allDone ? "🏆 太棒啦！本门课程全部通关！" : "🌟 答对啦！" + esc((fb.correct && fb.correct.text) || "观察得真仔细！")) + '</span>' +
          (STATE.roundIdx + 1 < rounds.length
            ? '<button type="button" class="audio-btn primary-voice" data-course-nav="1">下一题 →</button>'
            : '');
      }
    } else {
      STATE.roundTries += 1;
      var useReveal = STATE.roundTries >= 2 && fb.reveal && fb.reveal.audio;
      var clipObj = useReveal ? fb.reveal : fb.retry;
      if (clipObj && clipObj.audio) {
        playSingle(clipObj.audio, course.title_zh + " · 温和鼓励", clipObj.text || "再试一次吧～");
      } else {
        playSoftChime();
      }
      if (toast) {
        toast.className = "course-feedback-toast visible gentle";
        toast.innerHTML =
          '<span>🌱 ' + esc((clipObj && clipObj.text) || "没关系，不扣星，再看一看题图试试吧～") + '</span>' +
          (fb.reveal && fb.reveal.audio
            ? '<button type="button" class="audio-btn" data-audio-src="' + esc(fb.reveal.audio) +
              '" data-audio-title="揭晓答案提示" data-audio-sub="' + esc(fb.reveal.text || "") + '">💡 听答案提示</button>'
            : '');
      }
    }
  }

  /* ---------------- TAB 4: 11+ Picture Books & KPB2 v4 Reader ---------------- */
  var BOOK_FILTERS = [
    { key: "all", label: "全部绘本" },
    { key: "kpb4", label: "✨ 机关互动书" },
    { key: "branch", label: "🌿 分支书" },
    { key: "quiz", label: "❓ 理解题书" },
    { key: "bedtime", label: "🌙 睡前书" },
    { key: "new", label: "🆕 V10 新增" }
  ];

  function bookHasFilter(b, fKey) {
    if (fKey === "all") return true;
    var tags = (b.filter_keys || []);
    return tags.indexOf(fKey) !== -1;
  }

  function renderTab4() {
    var container = document.getElementById("panel-books");
    if (!container) return;
    var q = STATE.query.trim();
    var books = DATA.books.filter(function (b) {
      return bookMatches(b, q) && bookHasFilter(b, STATE.bookFilter);
    });

    var filterBarHtml = BOOK_FILTERS.map(function (f) {
      var cnt = DATA.books.filter(function (b) { return bookMatches(b, q) && bookHasFilter(b, f.key); }).length;
      var act = STATE.bookFilter === f.key ? " active" : "";
      return (
        '<button type="button" class="filter-chip' + act + '" data-book-filter="' + f.key + '">' +
          esc(f.label) + ' <span class="chip-num">(' + cnt + ')</span>' +
        '</button>'
      );
    }).join("");

    if (!books.length) {
      container.innerHTML = '<div class="filter-bar">' + filterBarHtml + '</div><div class="empty-state">没有匹配的绘本，请切换书架筛选标签。</div>';
      return;
    }

    if (STATE.bookIdx >= books.length) STATE.bookIdx = 0;
    var book = books[STATE.bookIdx];
    var pages = book.pages || [];
    if (STATE.pageIdx >= pages.length) STATE.pageIdx = 0;
    var page = pages[STATE.pageIdx] || {};

    var shelfHtml = books.map(function (b, idx) {
      var act = idx === STATE.bookIdx ? " active" : "";
      var tagBadges = (b.tags || []).map(function (t) {
        var cls = "badge-care";
        if (t.indexOf("机关") !== -1 || t.indexOf("互动") !== -1) cls = "badge-magic";
        else if (t.indexOf("分支") !== -1) cls = "badge-home";
        else if (t.indexOf("睡前") !== -1) cls = "badge-parent";
        else if (t.indexOf("理解") !== -1) cls = "badge-game";
        return '<span class="badge ' + cls + '">' + esc(t) + '</span>';
      }).join(" ");

      return (
        '<button type="button" class="catalog-item-btn' + act + '" data-select-book="' + idx + '">' +
          '<div class="catalog-item-top">' +
            '<span class="catalog-item-name">📖 ' + esc(b.title_zh) + '</span>' +
            (b.is_new ? '<span class="badge badge-new">新书</span>' : '') +
          '</div>' +
          '<div class="catalog-item-sub">' +
            '<span>ID ' + esc(b.content_id || b.id) + ' · ' + (b.pages ? b.pages.length : 0) + ' 页</span>' +
          '</div>' +
          '<div style="display:flex;flex-wrap:wrap;gap:4px;margin-top:3px;">' + tagBadges + '</div>' +
        '</button>'
      );
    }).join("");

    var shownImage = page.image;
    if (page.interaction && STATE.pageRevealed && !STATE.pageShowBefore && page.interaction.after_image) {
      shownImage = page.interaction.after_image;
    } else if (STATE.pageMono && page.mono_image) {
      shownImage = page.mono_image;
    }

    var pageDotsHtml = pages.map(function (p, pIdx) {
      var cls = "round-dot" + (pIdx === STATE.pageIdx ? " current" : "");
      var suffix = "";
      if (p.interaction) suffix = "✨";
      else if (p.branches && p.branches.length) suffix = "🔀";
      else if (p.questions && p.questions.length) suffix = "❓";
      return '<button type="button" class="' + cls + '" style="width:auto;padding:0 8px;" data-goto-page-idx="' + pIdx + '">P' + p.number + suffix + '</button>';
    }).join("");

    var interactionHtml = "";
    if (page.interaction) {
      var actKind = page.interaction.action;
      var actIcon = actKind === "shake" ? "👋 " : (actKind === "face_down" ? "🔄 " : "🎛️ ");
      var customLbl = page.interaction.label_zh || "";
      var btnText = customLbl
        ? (actIcon + customLbl)
        : (actKind === "shake"
            ? "👋 模拟摇一摇（触发掉落/变化画面与音效）"
            : actKind === "face_down"
              ? "🔄 模拟翻转扣下再翻起（触发夜空/变化画面与音效）"
              : "🎛️ 模拟转拨轮找一找（触发探头/变化画面与音效）");

      interactionHtml =
        '<div class="kpb4-action-panel">' +
          '<h4>✨ KPB2 v4 页内魔法机关页（动作：<code>' + esc(actKind) + '</code>）</h4>' +
          '<div style="font-size:13px;color:var(--ink-700);">' +
            esc(page.interaction.hint_zh || "在真机上做对应动作（或在睡前/关体感时转动拨轮）即可揭示隐藏变化画面！") +
          '</div>' +
          '<button type="button" class="kpb4-sim-btn" data-trigger-kpb4="' + esc(actKind) + '">' +
            (STATE.pageRevealed ? "🔁 再玩一次：" + btnText : btnText) +
          '</button>' +
          (STATE.pageRevealed
            ? '<div style="display:flex;align-items:center;justify-content:space-between;margin-top:10px;gap:8px;">' +
                '<span class="badge badge-home">✓ 已揭示 after_reveal 变化画面</span>' +
                '<button type="button" class="audio-btn" id="btn-toggle-before-after">' +
                  (STATE.pageShowBefore ? "👁️ 切回变化后 (after_reveal)" : "👁️ 对比互动前原图 (before)") +
                '</button>' +
              '</div>'
            : '') +
        '</div>';
    }

    var branchHtml = "";
    if (page.branches && page.branches.length) {
      branchHtml =
        '<div class="branch-panel">' +
          '<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">' +
            '<strong style="color:var(--sky);">🌿 分支路线选择：' + esc(page.branch_prompt || "你想走哪条路线？") + '</strong>' +
            (page.branch_audio
              ? '<button type="button" class="audio-btn" data-audio-src="' + esc(page.branch_audio) + '" data-audio-title="分支提问">🔊 听提问</button>'
              : '') +
          '</div>' +
          '<div class="branch-options-grid">' +
            page.branches.map(function (br, bIdx) {
              return (
                '<button type="button" class="branch-opt-btn" data-pick-branch="' + bIdx + '">' +
                  (br.image ? '<img src="' + encodePath(br.image) + '" alt="' + esc(br.label) + '">' : '') +
                  '<span>' + esc(br.label) + '</span>' +
                  '<span class="badge badge-mono">↪ 跳至第 ' + esc(br.target_page) + ' 页</span>' +
                '</button>'
              );
            }).join("") +
          '</div>' +
        '</div>';
    }

    var quizHtml = "";
    if (page.questions && page.questions.length) {
      quizHtml = page.questions.map(function (qz, qIdx) {
        var lockedNote = (page.interaction && !STATE.pageRevealed)
          ? '<div style="font-size:12px;color:var(--accent);margin-bottom:6px;">💡 提示：真机上先完成上方互动揭示，再弹出本页小问题（此处也可直接点击体验）：</div>'
          : '';
        return (
          '<div class="book-quiz-panel">' +
            lockedNote +
            '<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">' +
              '<strong>' + (qz.kind === "like" ? "💛 喜好互动：" : "❓ 页内理解题：") + esc(qz.prompt) + '</strong>' +
              (qz.audio
                ? '<button type="button" class="audio-btn" data-audio-src="' + esc(qz.audio) + '" data-audio-title="页内提问">🔊 听题目</button>'
                : '') +
            '</div>' +
            '<div class="branch-options-grid">' +
              (qz.options || []).map(function (op, oIdx) {
                return (
                  '<button type="button" class="branch-opt-btn" data-pick-book-quiz="' + qIdx + ':' + oIdx + '">' +
                    (op.image ? '<img src="' + encodePath(op.image) + '" alt="' + esc(op.label) + '">' : '') +
                    '<span>' + esc(op.label) + '</span>' +
                  '</button>'
                );
              }).join("") +
            '</div>' +
            '<div id="book-quiz-feedback-' + qIdx + '" style="margin-top:8px;font-size:13.5px;font-weight:700;"></div>' +
          '</div>'
        );
      }).join("");
    }

    var nextDisabled = (page.next_page === "end") || (page.next_page === null && STATE.pageIdx >= pages.length - 1);

    container.innerHTML =
      '<div class="filter-bar">' + filterBarHtml + '</div>' +
      '<div class="studio-split">' +
        '<aside class="catalog-sidebar" aria-label="绘本书架">' +
          '<div class="sidebar-title"><span>📚 团团绘本与互动书架</span><span>' + books.length + ' 本</span></div>' +
          shelfHtml +
        '</aside>' +
        '<section class="stage-card">' +
          '<div class="stage-toolbar">' +
            '<div class="stage-title-group">' +
              '<h3>📖 ' + esc(book.title_zh) + '</h3>' +
              '<p>' + esc(book.note || "翻页同步播放普通话朗读；支持分支跳转、页内问答与 KPB2 v4 摇一摇/翻转/拨轮揭示！") + '</p>' +
            '</div>' +
            '<div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">' +
              '<button type="button" class="pill-toggle-btn" id="btn-toggle-autonarrate" aria-pressed="' + String(STATE.autoNarrate) + '">' +
                (STATE.autoNarrate ? "🔊 翻页自动配音：开" : "🔇 翻页自动配音：关") +
              '</button>' +
              (page.mono_image
                ? '<button type="button" class="pill-toggle-btn" id="btn-toggle-mono" aria-pressed="' + String(STATE.pageMono) + '">' +
                    (STATE.pageMono ? "◐ 当前：1-bit 黑白" : "◑ 切换 1-bit 对照") +
                  '</button>'
                : '') +
              (STATE.branchStack.length
                ? '<button type="button" class="audio-btn" id="btn-pop-branch">↩ 返回上一分支点</button>'
                : '') +
            '</div>' +
          '</div>' +
          '<div class="book-reader-layout">' +
            '<div>' +
              renderEpdFrame({
                id: "book-epd-frame",
                image: shownImage,
                alt: book.title_zh + " 第" + page.number + "页",
                onUp: "book-prev",
                onOk: "book-speak-or-act",
                onDown: "book-next",
                onBack: "book-first"
              }) +
              '<div class="round-dots">' + pageDotsHtml + '</div>' +
            '</div>' +
            '<div>' +
              '<div class="narration-box">' +
                '<div class="narration-page-indicator">' +
                  '<span>第 ' + esc(page.number) + ' 页（共 ' + pages.length + ' 页）</span>' +
                  (page.next_page === "end" ? '<span class="badge badge-parent">本路线结尾页</span>' : '') +
                '</div>' +
                '<p class="narration-text">' + esc(page.text || "（无字轻柔画面页）") + '</p>' +
                '<div style="display:flex;flex-wrap:wrap;gap:8px;justify-content:space-between;">' +
                  (page.audio
                    ? '<button type="button" class="audio-btn primary-voice" data-audio-src="' + esc(page.audio) +
                      '" data-audio-title="' + esc(book.title_zh + " · 第" + page.number + "页") +
                      '" data-audio-sub="' + esc(page.text || "") + '">🔊 播放本页配音</button>'
                    : '<span></span>') +
                  '<div style="display:flex;gap:8px;">' +
                    '<button type="button" class="audio-btn" data-book-step="-1"' + (STATE.pageIdx <= 0 ? " disabled" : "") + '>← 上一页</button>' +
                    '<button type="button" class="audio-btn" data-book-step="1"' + (nextDisabled ? " disabled" : "") + '>' +
                      (page.next_page && typeof page.next_page === "number" ? "下一段 (P" + page.next_page + ") →" : "下一页 →") +
                    '</button>' +
                  '</div>' +
                '</div>' +
              '</div>' +
              interactionHtml +
              branchHtml +
              quizHtml +
            '</div>' +
          '</div>' +
        '</section>' +
      '</div>';

    STATE.visibleBooks = books;
  }

  function stepBookPage(dir, autoSpeak) {
    var books = STATE.visibleBooks || DATA.books;
    var book = books[STATE.bookIdx];
    if (!book || !book.pages || !book.pages.length) return;
    var pages = book.pages;
    var cur = pages[STATE.pageIdx];
    var nextIdx = STATE.pageIdx;

    if (dir > 0) {
      if (cur && cur.next_page === "end") return;
      if (cur && typeof cur.next_page === "number") {
        var found = findPageIdxByNumber(pages, cur.next_page);
        nextIdx = found !== -1 ? found : Math.min(pages.length - 1, STATE.pageIdx + 1);
      } else {
        nextIdx = Math.min(pages.length - 1, STATE.pageIdx + 1);
      }
    } else {
      nextIdx = Math.max(0, STATE.pageIdx - 1);
    }

    STATE.pageIdx = nextIdx;
    STATE.pageRevealed = false;
    STATE.pageShowBefore = false;
    renderTab4();
    var newPage = pages[STATE.pageIdx];
    if (autoSpeak && STATE.autoNarrate && newPage && newPage.audio) {
      playSingle(newPage.audio, book.title_zh + " · 第" + newPage.number + "页", newPage.text || "");
    }
  }

  function findPageIdxByNumber(pages, num) {
    for (var i = 0; i < pages.length; i++) {
      if (Number(pages[i].number) === Number(num)) return i;
    }
    return -1;
  }

  function triggerKpb4Interaction(actKind) {
    var books = STATE.visibleBooks || DATA.books;
    var book = books[STATE.bookIdx];
    if (!book) return;
    var page = (book.pages || [])[STATE.pageIdx];
    if (!page || !page.interaction) return;

    STATE.pageRevealed = true;
    STATE.pageShowBefore = false;
    renderTab4();

    var frameEl = document.getElementById("book-epd-frame");
    if (frameEl) {
      var animCls = actKind === "face_down" ? "do-flip" : (actKind === "dial_turn" ? "do-dial" : "do-shake");
      frameEl.classList.remove("do-shake", "do-flip", "do-dial");
      void frameEl.offsetWidth;
      frameEl.classList.add(animCls);
    }

    if (page.interaction.reveal_audio) {
      playSingle(page.interaction.reveal_audio, book.title_zh + " · 互动揭示音效", page.interaction.hint_zh || actKind);
    } else {
      playSoftChime();
      setDockStatus(book.title_zh + " · 内置揭示轻柔铃音", "KPB2 v4 " + actKind + " 动作已完成揭示");
    }
  }

  /* ---------------- TAB 5: Full Mandarin Voice Audition & Review Table ---------------- */
  var VOICE_CATS = [
    { key: "all", label: "全部语音" },
    { key: "guide", label: "🧭 操作引导（19 句）" },
    { key: "game_rules", label: "🎲 游戏口头规则" },
    { key: "companion", label: "💛 三性格日常陪伴（84 句）" },
    { key: "care", label: "🛁 照顾与一周回顾" }
  ];

  var VOICE_TEMPS = [
    { key: "all", label: "全部性格" },
    { key: "curious", label: "🔍 好奇型" },
    { key: "gentle", label: "🌸 温柔型" },
    { key: "lively", label: "⚡ 活泼型" }
  ];

  function getFilteredVoices() {
    var q = STATE.query.trim();
    return DATA.voices.filter(function (v) {
      if (!voiceMatches(v, q)) return false;
      if (STATE.voiceCat !== "all" && v.category !== STATE.voiceCat) return false;
      if (STATE.voiceTemp !== "all" && v.temperament !== STATE.voiceTemp) return false;
      return true;
    });
  }

  function renderTab5() {
    var container = document.getElementById("panel-voices");
    if (!container) return;
    var q = STATE.query.trim();

    var catChips = VOICE_CATS.map(function (c) {
      var cnt = DATA.voices.filter(function (v) {
        return voiceMatches(v, q) && (c.key === "all" || v.category === c.key);
      }).length;
      var act = STATE.voiceCat === c.key ? " active" : "";
      return (
        '<button type="button" class="filter-chip' + act + '" data-voice-cat="' + c.key + '">' +
          esc(c.label) + ' <span class="chip-num">(' + cnt + ')</span>' +
        '</button>'
      );
    }).join("");

    var tempChips = VOICE_TEMPS.map(function (t) {
      var act = STATE.voiceTemp === t.key ? " active" : "";
      return (
        '<button type="button" class="filter-chip' + act + '" data-voice-temp="' + t.key + '">' +
          esc(t.label) +
        '</button>'
      );
    }).join("");

    var filtered = getFilteredVoices();
    var checkedTotal = Object.keys(STATE.checkedVoices).filter(function (k) { return STATE.checkedVoices[k]; }).length;

    var rowsHtml = filtered.map(function (v, idx) {
      var domKey = String(v.uid || (v.category + "_" + v.id + "_" + idx));
      var isChecked = Boolean(STATE.checkedVoices[domKey]);
      var shortVoice = v.voice_name ? String(v.voice_name).replace(/^zh-CN-/, "") : "";
      return (
        '<tr data-voice-src="' + esc(v.audio) + '" data-voice-key="' + esc(domKey) + '">' +
          '<td style="width:98px;">' +
            '<button type="button" class="audio-btn primary-voice" data-audio-src="' + esc(v.audio) +
            '" data-audio-title="' + esc("[" + v.id + "] " + v.category_zh) +
            '" data-audio-sub="' + esc(v.text) + '">▶ 试听</button>' +
          '</td>' +
          '<td style="width:110px;"><span class="badge badge-mono">#' + esc(v.id) + '</span></td>' +
          '<td style="width:200px;">' +
            '<span class="badge ' + voiceCatBadge(v.category) + '">' + esc(v.category_zh) + '</span>' +
            (v.temperament_zh && v.temperament_zh !== "全部"
              ? ' <span class="badge badge-mono">' + esc(v.temperament_zh) + '</span>'
              : '') +
            (shortVoice
              ? '<div style="margin-top:4px;"><span class="badge badge-voice" title="' + esc((v.tts_engine || "tts") + " · " + v.voice_name) + '">🎙️ ' + esc(shortVoice) + '</span></div>'
              : '') +
          '</td>' +
          '<td style="color:var(--ink-700);font-size:13px;">' + esc(v.when_zh || v.slug || "—") + '</td>' +
          '<td style="font-weight:700;color:var(--ink-900);">“' + esc(v.text) + '”</td>' +
          '<td style="width:190px;">' +
            '<label style="display:inline-flex;align-items:center;gap:6px;cursor:pointer;font-size:12px;">' +
              '<input type="checkbox" data-check-voice="' + esc(domKey) + '"' + (isChecked ? " checked" : "") + '>' +
              '<span class="badge badge-draft">' + (isChecked ? "✓ 已试听备忘" : "草稿待审 (approved=false)") + '</span>' +
            '</label>' +
          '</td>' +
        '</tr>'
      );
    }).join("");

    container.innerHTML =
      '<div class="section-banner">' +
        '<div>' +
          '<h2>全量新增中文语音逐句试听与成人审核总表</h2>' +
          '<p>全部语音均严格保持 <code>approved=false</code>（<code>draft_for_parent_audition</code>）草稿状态，供家长逐句试听把关后再打包入卡。</p>' +
        '</div>' +
        '<div style="display:flex;flex-wrap:wrap;gap:8px;">' +
          '<button type="button" class="audio-btn primary-voice" id="btn-seq-play-voices">▶ 本组连播试听 (' + filtered.length + ' 句)</button>' +
          '<button type="button" class="audio-btn" id="btn-export-voice-notes">📥 导出试听勾选 (' + checkedTotal + ')</button>' +
        '</div>' +
      '</div>' +
      '<div class="filter-bar">' + catChips + '</div>' +
      '<div class="voice-toolbar">' +
        '<div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;">' +
          '<span style="font-size:13px;color:var(--ink-500);font-weight:700;">性格筛选：</span>' + tempChips +
        '</div>' +
        '<span style="font-size:13px;color:var(--ink-500);">当前筛选共 <strong>' + filtered.length + '</strong> 条语音</span>' +
      '</div>' +
      (filtered.length
        ? '<div class="voice-table-wrap"><table class="voice-table">' +
            '<thead><tr><th>点播</th><th>ID / 槽位</th><th>分类 / 性格</th><th>触发场景</th><th>中文台词</th><th>草稿状态 / 本地标记</th></tr></thead>' +
            '<tbody>' + rowsHtml + '</tbody>' +
          '</table></div>'
        : '<div class="empty-state">没有匹配的语音条目。</div>');

    STATE.visibleVoices = filtered;
  }

  function voiceCatBadge(cat) {
    if (cat === "guide") return "badge-guide";
    if (cat === "game_rules") return "badge-game";
    if (cat === "companion") return "badge-home";
    return "badge-care";
  }

  /* ---------------- Lightbox Inspector ---------------- */
  function openLightbox(listName, idx) {
    var list = listName === "tab2" ? (STATE.tab2Visible || []) : (STATE.tab1Visible || []);
    if (!list.length || idx < 0 || idx >= list.length) return;
    STATE.lightboxList = list;
    STATE.lightboxIdx = idx;
    renderLightbox();
    var modal = document.getElementById("lightbox-backdrop");
    if (modal) modal.classList.add("open");
  }

  function closeLightbox() {
    var modal = document.getElementById("lightbox-backdrop");
    if (modal) modal.classList.remove("open");
    STATE.lightboxIdx = -1;
  }

  function stepLightbox(delta) {
    if (!STATE.lightboxList.length || STATE.lightboxIdx < 0) return;
    STATE.lightboxIdx = (STATE.lightboxIdx + delta + STATE.lightboxList.length) % STATE.lightboxList.length;
    renderLightbox();
  }

  function renderLightbox() {
    var body = document.getElementById("lightbox-content");
    if (!body || STATE.lightboxIdx < 0) return;
    var s = STATE.lightboxList[STATE.lightboxIdx];
    if (!s) return;

    var audioBtns = [];
    if (s.rule_audio) {
      audioBtns.push('<button type="button" class="audio-btn primary-voice" data-audio-src="' + esc(s.rule_audio) + '" data-audio-title="' + esc(s.title_zh) + '">🗣️ 播放中文口头规则</button>');
    }
    if (s.guide_voice_audio) {
      audioBtns.push('<button type="button" class="audio-btn primary-voice" data-audio-src="' + esc(s.guide_voice_audio) + '" data-audio-title="' + esc(s.title_zh) + '">🗣️ 播放中文引导语音</button>');
    }
    if (s.audio) {
      audioBtns.push('<button type="button" class="audio-btn" data-audio-src="' + esc(s.audio) + '" data-audio-title="' + esc(s.title_zh) + '">🔊 播放关联提示音</button>');
    }

    body.innerHTML =
      '<div class="lightbox-top">' +
        '<div>' +
          '<strong style="font-size:18px;">' + esc(s.title_zh) + '</strong> ' +
          '<span class="badge badge-mono">' + (STATE.lightboxIdx + 1) + ' / ' + STATE.lightboxList.length + ' · ' + esc(s.image) + '</span>' +
          (s.guide_tip_zh ? '<div style="font-size:13px;color:var(--sage);margin-top:3px;">🕹️ 操作方式：' + esc(s.guide_tip_zh) + '</div>' : '') +
        '</div>' +
        '<div style="display:flex;flex-wrap:wrap;gap:8px;">' +
          audioBtns.join("") +
          '<button type="button" class="pill-toggle-btn" id="btn-lb-zoom" aria-pressed="' + String(STATE.lightboxZoom2x) + '">' +
            (STATE.lightboxZoom2x ? "🔍 还原适配大小" : "🔍 200% 像素级放大") +
          '</button>' +
          '<button type="button" class="audio-btn" id="btn-lb-prev">← 上一张</button>' +
          '<button type="button" class="audio-btn" id="btn-lb-next">下一张 →</button>' +
          '<button type="button" class="audio-btn" id="btn-lb-close">✕ 关闭 (Esc)</button>' +
        '</div>' +
      '</div>' +
      '<div class="lightbox-stage' + (STATE.lightboxZoom2x ? " zoom-2x" : "") + '">' +
        renderEpdFrame({
          image: s.image,
          alt: s.title_zh,
          onUp: "lb-prev",
          onDown: "lb-next",
          onOk: "lb-audio",
          onBack: "lb-close"
        }) +
      '</div>';
  }

  /* ---------------- Tab Switching & Full Render ---------------- */
  function switchTab(tabName) {
    STATE.activeTab = tabName;
    var btns = document.querySelectorAll(".main-tab-btn");
    for (var i = 0; i < btns.length; i++) {
      var b = btns[i];
      b.setAttribute("aria-selected", String(b.getAttribute("data-tab") === tabName));
    }
    var panels = document.querySelectorAll(".tab-panel");
    for (var j = 0; j < panels.length; j++) {
      var p = panels[j];
      p.classList.toggle("active", p.id === "panel-" + tabName);
    }
    renderActiveTab();
    updatePlayingHighlights();
  }

  function renderActiveTab() {
    if (STATE.activeTab === "screens") renderTab1();
    else if (STATE.activeTab === "games") renderTab2();
    else if (STATE.activeTab === "courses") renderTab3();
    else if (STATE.activeTab === "books") renderTab4();
    else if (STATE.activeTab === "voices") renderTab5();
  }

  /* ---------------- Event Delegation & Keyboard Support ---------------- */
  document.addEventListener("click", function (ev) {
    var target = ev.target;
    if (!(target instanceof Element)) return;

    var stopPropEl = target.closest("[data-stop-prop]");
    if (stopPropEl) {
      ev.stopPropagation();
    }

    var audioBtn = target.closest("[data-audio-src]");
    if (audioBtn) {
      var src = audioBtn.getAttribute("data-audio-src");
      var title = audioBtn.getAttribute("data-audio-title") || "";
      var sub = audioBtn.getAttribute("data-audio-sub") || "";
      playSingle(src, title, sub, false);
      return;
    }

    var hwBtn = target.closest("[data-hw-action]");
    if (hwBtn) {
      ev.stopPropagation();
      handleHardwareAction(hwBtn.getAttribute("data-hw-action"));
      return;
    }

    var tabBtn = target.closest(".main-tab-btn");
    if (tabBtn) {
      switchTab(tabBtn.getAttribute("data-tab"));
      return;
    }

    var statBtn = target.closest("[data-goto-tab]");
    if (statBtn) {
      switchTab(statBtn.getAttribute("data-goto-tab"));
      return;
    }

    var frameBtn = target.closest("[data-set-frame]");
    if (frameBtn) {
      STATE.frameMode = frameBtn.getAttribute("data-set-frame");
      document.body.setAttribute("data-frame", STATE.frameMode);
      var fBtns = document.querySelectorAll("[data-set-frame]");
      for (var i = 0; i < fBtns.length; i++) {
        fBtns[i].classList.toggle("active", fBtns[i].getAttribute("data-set-frame") === STATE.frameMode);
      }
      return;
    }

    if (target.closest("#btn-toggle-safezone")) {
      STATE.safeZone = !STATE.safeZone;
      document.body.setAttribute("data-safezone", STATE.safeZone ? "on" : "off");
      target.closest("#btn-toggle-safezone").setAttribute("aria-pressed", String(STATE.safeZone));
      return;
    }

    var t1Btn = target.closest("[data-t1-cat]");
    if (t1Btn) {
      STATE.tab1Cat = t1Btn.getAttribute("data-t1-cat");
      renderTab1();
      updatePlayingHighlights();
      return;
    }

    var t2Btn = target.closest("[data-t2-cat]");
    if (t2Btn) {
      STATE.tab2Cat = t2Btn.getAttribute("data-t2-cat");
      renderTab2();
      updatePlayingHighlights();
      return;
    }

    var synthGrpBtn = target.closest("[data-play-synth-group]");
    if (synthGrpBtn) {
      var gKey = synthGrpBtn.getAttribute("data-play-synth-group");
      var tracks = (DATA.synth && DATA.synth[gKey]) || [];
      startQueue(tracks.map(function (t) {
        return { audio: t.audio, title: t.title_zh, subtitle: t.subtitle_zh || gKey };
      }), gKey);
      return;
    }

    var lbTrigger = target.closest("[data-open-lightbox]");
    if (lbTrigger) {
      openLightbox(lbTrigger.getAttribute("data-open-lightbox"), Number(lbTrigger.getAttribute("data-lb-idx")));
      return;
    }

    if (target.id === "lightbox-backdrop" || target.closest("#btn-lb-close")) {
      closeLightbox();
      return;
    }
    if (target.closest("#btn-lb-prev")) { stepLightbox(-1); return; }
    if (target.closest("#btn-lb-next")) { stepLightbox(1); return; }
    if (target.closest("#btn-lb-zoom")) {
      STATE.lightboxZoom2x = !STATE.lightboxZoom2x;
      renderLightbox();
      return;
    }

    var selCourse = target.closest("[data-select-course]");
    if (selCourse) {
      STATE.courseIdx = Number(selCourse.getAttribute("data-select-course"));
      STATE.roundIdx = 0;
      STATE.optionFocus = 0;
      STATE.roundTries = 0;
      renderTab3();
      var pickedCourse = (STATE.visibleCourses || DATA.courses)[STATE.courseIdx];
      if (pickedCourse && pickedCourse.intro_audio) {
        playSingle(pickedCourse.intro_audio, pickedCourse.title_zh + " · 开场引导", pickedCourse.intro_text || "");
      }
      return;
    }

    var selRound = target.closest("[data-select-round]");
    if (selRound) {
      STATE.roundIdx = Number(selRound.getAttribute("data-select-round"));
      STATE.optionFocus = 0;
      STATE.roundTries = 0;
      renderTab3();
      var cNow = (STATE.visibleCourses || DATA.courses)[STATE.courseIdx];
      var rNow = cNow && cNow.rounds ? cNow.rounds[STATE.roundIdx] : null;
      if (rNow && rNow.prompt_audio) {
        playSingle(rNow.prompt_audio, cNow.title_zh + " · 第" + (STATE.roundIdx + 1) + "题", rNow.prompt_text || "");
      }
      return;
    }

    var courseNav = target.closest("[data-course-nav]");
    if (courseNav) {
      var delta = Number(courseNav.getAttribute("data-course-nav"));
      var cObj = (STATE.visibleCourses || DATA.courses)[STATE.courseIdx];
      if (cObj && cObj.rounds && cObj.rounds.length) {
        STATE.roundIdx = Math.max(0, Math.min(cObj.rounds.length - 1, STATE.roundIdx + delta));
        STATE.optionFocus = 0;
        STATE.roundTries = 0;
        renderTab3();
        var nextR = cObj.rounds[STATE.roundIdx];
        if (nextR && nextR.prompt_audio) {
          playSingle(nextR.prompt_audio, cObj.title_zh + " · 第" + (STATE.roundIdx + 1) + "题", nextR.prompt_text || "");
        }
      }
      return;
    }

    if (target.closest("[data-toggle-course-subtitle]")) {
      STATE.courseSubtitles = !STATE.courseSubtitles;
      renderTab3();
      updatePlayingHighlights();
      return;
    }

    var setCourseSub = target.closest("[data-set-course-sub]");
    if (setCourseSub) {
      STATE.courseSubtitles = setCourseSub.getAttribute("data-set-course-sub") === "1";
      renderTab3();
      updatePlayingHighlights();
      return;
    }

    if (target.closest("#btn-reset-course")) {
      var cReset = (STATE.visibleCourses || DATA.courses)[STATE.courseIdx];
      if (cReset && cReset.rounds) {
        cReset.rounds.forEach(function (_r, rI) { delete STATE.roundSolved[cReset.id + ":" + rI]; });
      }
      STATE.roundIdx = 0;
      STATE.optionFocus = 0;
      STATE.roundTries = 0;
      renderTab3();
      return;
    }

    var pickOpt = target.closest("[data-pick-option]");
    if (pickOpt) {
      answerCourseOption(Number(pickOpt.getAttribute("data-pick-option")));
      return;
    }

    var bFilter = target.closest("[data-book-filter]");
    if (bFilter) {
      STATE.bookFilter = bFilter.getAttribute("data-book-filter");
      STATE.bookIdx = 0;
      STATE.pageIdx = 0;
      STATE.pageRevealed = false;
      STATE.branchStack = [];
      renderTab4();
      return;
    }

    var selBook = target.closest("[data-select-book]");
    if (selBook) {
      STATE.bookIdx = Number(selBook.getAttribute("data-select-book"));
      STATE.pageIdx = 0;
      STATE.pageRevealed = false;
      STATE.pageShowBefore = false;
      STATE.branchStack = [];
      renderTab4();
      var bNow = (STATE.visibleBooks || DATA.books)[STATE.bookIdx];
      var p0 = bNow && bNow.pages ? bNow.pages[0] : null;
      if (STATE.autoNarrate && p0 && p0.audio) {
        playSingle(p0.audio, bNow.title_zh + " · 第" + p0.number + "页", p0.text || "");
      }
      return;
    }

    var gotoP = target.closest("[data-goto-page-idx]");
    if (gotoP) {
      STATE.pageIdx = Number(gotoP.getAttribute("data-goto-page-idx"));
      STATE.pageRevealed = false;
      STATE.pageShowBefore = false;
      renderTab4();
      var bCur = (STATE.visibleBooks || DATA.books)[STATE.bookIdx];
      var pCur = bCur && bCur.pages ? bCur.pages[STATE.pageIdx] : null;
      if (STATE.autoNarrate && pCur && pCur.audio) {
        playSingle(pCur.audio, bCur.title_zh + " · 第" + pCur.number + "页", pCur.text || "");
      }
      return;
    }

    var bookStep = target.closest("[data-book-step]");
    if (bookStep) {
      stepBookPage(Number(bookStep.getAttribute("data-book-step")), true);
      return;
    }

    if (target.closest("#btn-toggle-autonarrate")) {
      STATE.autoNarrate = !STATE.autoNarrate;
      renderTab4();
      return;
    }

    if (target.closest("#btn-toggle-mono")) {
      STATE.pageMono = !STATE.pageMono;
      renderTab4();
      return;
    }

    var kpb4Btn = target.closest("[data-trigger-kpb4]");
    if (kpb4Btn) {
      triggerKpb4Interaction(kpb4Btn.getAttribute("data-trigger-kpb4"));
      return;
    }

    if (target.closest("#btn-toggle-before-after")) {
      STATE.pageShowBefore = !STATE.pageShowBefore;
      renderTab4();
      return;
    }

    var branchBtn = target.closest("[data-pick-branch]");
    if (branchBtn) {
      var bIdx = Number(branchBtn.getAttribute("data-pick-branch"));
      var bk = (STATE.visibleBooks || DATA.books)[STATE.bookIdx];
      var pg = bk && bk.pages ? bk.pages[STATE.pageIdx] : null;
      var br = pg && pg.branches ? pg.branches[bIdx] : null;
      if (bk && br) {
        STATE.branchStack.push(STATE.pageIdx);
        var destIdx = findPageIdxByNumber(bk.pages, br.target_page);
        if (destIdx !== -1) {
          STATE.pageIdx = destIdx;
          STATE.pageRevealed = false;
          renderTab4();
          var destPage = bk.pages[destIdx];
          var clip = br.audio || (destPage && destPage.audio);
          if (clip) {
            playSingle(clip, bk.title_zh + " · 路线选择：" + br.label, destPage ? destPage.text : "");
          }
        }
      }
      return;
    }

    if (target.closest("#btn-pop-branch")) {
      if (STATE.branchStack.length) {
        STATE.pageIdx = STATE.branchStack.pop();
        STATE.pageRevealed = false;
        renderTab4();
      }
      return;
    }

    var bQuizBtn = target.closest("[data-pick-book-quiz]");
    if (bQuizBtn) {
      var parts = bQuizBtn.getAttribute("data-pick-book-quiz").split(":");
      var qI = Number(parts[0]);
      var oI = Number(parts[1]);
      var bkQ = (STATE.visibleBooks || DATA.books)[STATE.bookIdx];
      var pgQ = bkQ && bkQ.pages ? bkQ.pages[STATE.pageIdx] : null;
      var qObj = pgQ && pgQ.questions ? pgQ.questions[qI] : null;
      var optObj = qObj && qObj.options ? qObj.options[oI] : null;
      if (qObj && optObj) {
        if (optObj.audio) {
          playSingle(optObj.audio, "绘本问答：" + optObj.label, qObj.prompt || "");
        } else {
          playSoftChime();
        }
        var fbBox = document.getElementById("book-quiz-feedback-" + qI);
        if (fbBox) {
          if (qObj.kind === "like" || qObj.answer_index === null || qObj.answer_index === undefined) {
            fbBox.style.color = "var(--sage)";
            fbBox.textContent = "💛 团团记住了你的选择：“" + optObj.label + "”！";
          } else if (optObj.is_correct || oI === qObj.answer_index) {
            fbBox.style.color = "var(--sage)";
            fbBox.textContent = "🌟 答对啦！正是“" + optObj.label + "”！";
          } else {
            fbBox.style.color = "var(--gold)";
            fbBox.textContent = "🌱 再听一听故事，看看是不是别的答案呢？";
          }
        }
      }
      return;
    }

    var vCat = target.closest("[data-voice-cat]");
    if (vCat) {
      STATE.voiceCat = vCat.getAttribute("data-voice-cat");
      renderTab5();
      updatePlayingHighlights();
      return;
    }

    var vTemp = target.closest("[data-voice-temp]");
    if (vTemp) {
      STATE.voiceTemp = vTemp.getAttribute("data-voice-temp");
      renderTab5();
      updatePlayingHighlights();
      return;
    }

    if (target.closest("#btn-seq-play-voices")) {
      var vList = STATE.visibleVoices || getFilteredVoices();
      startQueue(vList.map(function (v, idx) {
        return {
          audio: v.audio,
          title: "#" + v.id + " " + v.category_zh,
          subtitle: v.text,
          domKey: String(v.uid || (v.category + "_" + v.id + "_" + idx))
        };
      }), "语音本组连播");
      return;
    }

    if (target.closest("#btn-export-voice-notes")) {
      var blob = new Blob([JSON.stringify({
        exported_at: new Date().toISOString(),
        reviewer_note: "draft_audition_marks",
        checked_ids: STATE.checkedVoices
      }, null, 2)], { type: "application/json" });
      var a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "tuantuan_v10_voice_audition_marks.json";
      a.click();
      return;
    }

    if (target.closest("#dock-play-toggle")) {
      if (!currentClipUrl) return;
      if (audioEl.paused) audioEl.play();
      else audioEl.pause();
      return;
    }

    if (target.closest("#dock-stop-queue")) {
      stopAudioAll();
      return;
    }

    if (target.closest("#dock-speed-btn")) {
      playbackRate = playbackRate === 1.0 ? 1.25 : 1.0;
      audioEl.playbackRate = playbackRate;
      target.closest("#dock-speed-btn").textContent = playbackRate.toFixed(2).replace(".00", ".0") + "x";
      return;
    }
  });

  document.addEventListener("change", function (ev) {
    var target = ev.target;
    if (!(target instanceof Element)) return;
    if (target.hasAttribute("data-check-voice")) {
      var k = target.getAttribute("data-check-voice");
      STATE.checkedVoices[k] = Boolean(target.checked);
      saveCheckedVoices();
      renderTab5();
      updatePlayingHighlights();
    }
  });

  function handleHardwareAction(act) {
    if (act === "course-up" || act === "course-down") {
      var c = (STATE.visibleCourses || DATA.courses)[STATE.courseIdx];
      var r = c && c.rounds ? c.rounds[STATE.roundIdx] : null;
      if (!r || !r.options || !r.options.length) return;
      var len = r.options.length;
      STATE.optionFocus = (STATE.optionFocus + (act === "course-down" ? 1 : -1) + len) % len;
      renderTab3();
      var opt = r.options[STATE.optionFocus];
      if (opt && opt.audio) {
        playSingle(opt.audio, "拨轮选中：" + opt.label, c.title_zh);
      }
    } else if (act === "course-ok") {
      answerCourseOption(STATE.optionFocus);
    } else if (act === "course-prev-round") {
      if (STATE.roundIdx > 0) {
        STATE.roundIdx -= 1;
        STATE.optionFocus = 0;
        renderTab3();
      }
    } else if (act === "book-prev") {
      stepBookPage(-1, true);
    } else if (act === "book-next") {
      stepBookPage(1, true);
    } else if (act === "book-speak-or-act") {
      var bk = (STATE.visibleBooks || DATA.books)[STATE.bookIdx];
      var pg = bk && bk.pages ? bk.pages[STATE.pageIdx] : null;
      if (!pg) return;
      if (pg.interaction && !STATE.pageRevealed) {
        triggerKpb4Interaction(pg.interaction.action);
      } else if (pg.audio) {
        playSingle(pg.audio, bk.title_zh + " · 第" + pg.number + "页", pg.text || "");
      }
    } else if (act === "book-first") {
      STATE.pageIdx = 0;
      STATE.pageRevealed = false;
      renderTab4();
    } else if (act === "lb-prev") {
      stepLightbox(-1);
    } else if (act === "lb-next") {
      stepLightbox(1);
    } else if (act === "lb-close") {
      closeLightbox();
    } else if (act === "lb-audio") {
      var s = STATE.lightboxList[STATE.lightboxIdx];
      if (s) {
        var clip = s.rule_audio || s.guide_voice_audio || s.audio;
        playSingle(clip, s.title_zh, s.guide_tip_zh || "");
      }
    }
  }

  document.addEventListener("keydown", function (ev) {
    var activeTag = document.activeElement ? document.activeElement.tagName : "";
    if (activeTag === "INPUT" || activeTag === "TEXTAREA") {
      if (ev.key === "Escape") {
        document.activeElement.blur();
      }
      return;
    }

    if (STATE.lightboxIdx >= 0) {
      if (ev.key === "Escape") { closeLightbox(); ev.preventDefault(); }
      else if (ev.key === "ArrowLeft") { stepLightbox(-1); ev.preventDefault(); }
      else if (ev.key === "ArrowRight") { stepLightbox(1); ev.preventDefault(); }
      return;
    }

    if (STATE.activeTab === "courses") {
      if (ev.key === "ArrowUp") { handleHardwareAction("course-up"); ev.preventDefault(); }
      else if (ev.key === "ArrowDown") { handleHardwareAction("course-down"); ev.preventDefault(); }
      else if (ev.key === "Enter") { handleHardwareAction("course-ok"); ev.preventDefault(); }
      else if (ev.key === "1" || ev.key === "2" || ev.key === "3") {
        answerCourseOption(Number(ev.key) - 1);
        ev.preventDefault();
      }
    } else if (STATE.activeTab === "books") {
      if (ev.key === "ArrowLeft") { stepBookPage(-1, true); ev.preventDefault(); }
      else if (ev.key === "ArrowRight") { stepBookPage(1, true); ev.preventDefault(); }
    }
  });

  /* ---------------- Initialization ---------------- */
  function init() {
    var searchInput = document.getElementById("global-search-input");
    var clearBtn = document.getElementById("global-search-clear");
    if (searchInput) {
      searchInput.addEventListener("input", function () {
        STATE.query = searchInput.value || "";
        if (clearBtn) clearBtn.classList.toggle("visible", Boolean(STATE.query));
        updateGlobalSearchBadges();
        renderActiveTab();
        updatePlayingHighlights();
      });
    }
    if (clearBtn && searchInput) {
      clearBtn.addEventListener("click", function () {
        searchInput.value = "";
        STATE.query = "";
        clearBtn.classList.remove("visible");
        updateGlobalSearchBadges();
        renderActiveTab();
      });
    }

    var prog = document.getElementById("dock-progress");
    if (prog) {
      prog.addEventListener("input", function () {
        if (audioEl.duration && isFinite(audioEl.duration)) {
          audioEl.currentTime = (Number(prog.value) / 100) * audioEl.duration;
        }
      });
    }

    renderHeaderStats();
    updateGlobalSearchBadges();
    renderActiveTab();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
"""


def render_portal_html(portal_data: dict) -> str:
    """Render the complete self-contained index.html with embedded JSON data."""
    safe_json = json.dumps(portal_data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f"""<!doctype html>
<html lang="zh-Hans">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>团团智能宠物 V9–V10 全景画面与课程绘本试听检阅台</title>
  <style>{CSS_STYLES}</style>
</head>
<body data-frame="bezel" data-safezone="off">
  <header class="portal-header">
    <div class="header-inner">
      <div class="brand-row">
        <div class="brand-identity">
          <div class="mascot-badge" aria-hidden="true">
            <svg width="38" height="38" viewBox="0 0 48 48" fill="none">
              <path d="M10 18L14 7L22 14H26L34 7L38 18C40.5 21.5 41 27 39 32C36.5 38 30.5 41 24 41C17.5 41 11.5 38 9 32C7 27 7.5 21.5 10 18Z" fill="#FFFDF8" stroke="#1B2420" stroke-width="3" stroke-linejoin="round"/>
              <circle cx="18.5" cy="25.5" r="2.6" fill="#1B2420"/>
              <circle cx="29.5" cy="25.5" r="2.6" fill="#1B2420"/>
              <path d="M21.5 30.5Q24 33 26.5 30.5" stroke="#D45834" stroke-width="2.6" stroke-linecap="round"/>
              <circle cx="14" cy="29.5" r="2.2" fill="#F4B8A8"/>
              <circle cx="34" cy="29.5" r="2.2" fill="#F4B8A8"/>
            </svg>
          </div>
          <div class="brand-title-wrap">
            <h1>
              团团智能宠物 · 全景画面与课程绘本试听检阅台
              <span class="version-stamp">V9–V10 STUDIO</span>
            </h1>
            <p class="brand-subtitle">微雪 3.97 寸 800×480 电子纸真机像素图 · 9 门启蒙课互动试玩 · 11+ 本绘本与 KPB2 v4 物理互动 · 全量普通话语音审核</p>
          </div>
        </div>

        <div class="global-controls">
          <div class="search-box">
            <span class="search-icon">🔎</span>
            <input id="global-search-input" type="search" placeholder="搜索画面、游戏、儿歌、课程、绘本或中文台词..." aria-label="全局关键词搜索">
            <button id="global-search-clear" type="button" class="search-clear" title="清空搜索">×</button>
          </div>

          <div class="segmented-toggle" role="group" aria-label="墨水屏仿真外框与纯净原图模式切换">
            <button type="button" class="active" data-set-frame="bezel">🖼️ 墨水屏仿真机身外框</button>
            <button type="button" data-set-frame="clean">🔍 纯净原图无框检阅</button>
          </div>

          <button type="button" class="pill-toggle-btn" id="btn-toggle-safezone" aria-pressed="false" title="显示 SceneComposer 四角状态栏安全区边界">
            📐 四角安全区参考线
          </button>
        </div>
      </div>

      <div id="stats-strip" class="stats-strip" aria-label="全景资产统计"></div>
    </div>
  </header>

  <nav class="tabs-nav-bar" aria-label="五大检阅工作台切换">
    <div class="tabs-nav-inner" role="tablist">
      <button type="button" role="tab" class="main-tab-btn" data-tab="screens" aria-selected="true">
        1. 全景固件画面与操作引导
        <span id="badge-count-screens" class="tab-count-badge">0</span>
        <span id="hit-badge-screens" class="tab-hit-badge"></span>
      </button>
      <button type="button" role="tab" class="main-tab-btn" data-tab="games" aria-selected="false">
        2. 游戏大本营 &amp; 儿歌/节奏/乐器
        <span id="badge-count-games" class="tab-count-badge">0</span>
        <span id="hit-badge-games" class="tab-hit-badge"></span>
      </button>
      <button type="button" role="tab" class="main-tab-btn" data-tab="courses" aria-selected="false">
        3. 9 门 KPG1 课程互动试玩器
        <span id="badge-count-courses" class="tab-count-badge">0</span>
        <span id="hit-badge-courses" class="tab-hit-badge"></span>
      </button>
      <button type="button" role="tab" class="main-tab-btn" data-tab="books" aria-selected="false">
        4. 11+ 本绘本与 KPB2 v4 阅读器
        <span id="badge-count-books" class="tab-count-badge">0</span>
        <span id="hit-badge-books" class="tab-hit-badge"></span>
      </button>
      <button type="button" role="tab" class="main-tab-btn" data-tab="voices" aria-selected="false">
        5. 全量新增语音逐句试听总表
        <span id="badge-count-voices" class="tab-count-badge">0</span>
        <span id="hit-badge-voices" class="tab-hit-badge"></span>
      </button>
    </div>
  </nav>

  <main class="portal-main">
    <section id="panel-screens" class="tab-panel active" role="tabpanel"></section>
    <section id="panel-games" class="tab-panel" role="tabpanel"></section>
    <section id="panel-courses" class="tab-panel" role="tabpanel"></section>
    <section id="panel-books" class="tab-panel" role="tabpanel"></section>
    <section id="panel-voices" class="tab-panel" role="tabpanel"></section>
  </main>

  <div class="audio-dock" role="region" aria-label="全局音频试听控制条">
    <button type="button" id="dock-play-toggle" class="dock-play-btn" title="播放 / 暂停">▶</button>
    <div class="dock-info">
      <div id="dock-title" class="dock-title">点击任意画面提示音、儿歌、课程题目或语音行即可试听</div>
      <div id="dock-sub" class="dock-sub">支持本地双击 file:// 打开与本地 HTTP 服务点播 · 自动防叠音</div>
    </div>
    <input id="dock-progress" class="dock-progress" type="range" min="0" max="100" value="0" aria-label="播放进度">
    <button type="button" id="dock-speed-btn" class="dock-mini-btn" title="切换语速">1.0x</button>
    <button type="button" id="dock-stop-queue" class="dock-mini-btn" style="display:none;">⏹ 停止连播</button>
  </div>

  <div id="lightbox-backdrop" class="lightbox-backdrop" role="dialog" aria-modal="true" aria-label="800x480 高清原图放大检阅灯箱">
    <div id="lightbox-content" class="lightbox-dialog"></div>
  </div>

  <script id="portal-data" type="application/json">{safe_json}</script>
  <script>{JS_APP}</script>
</body>
</html>
"""
