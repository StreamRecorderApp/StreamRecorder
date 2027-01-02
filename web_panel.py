import asyncio
import heapq
import json
import os
from html import escape
from pathlib import Path
import re
import shutil
import struct
import subprocess
import time
import uuid
from typing import Any
from urllib.parse import quote, urlparse
from aiohttp import web

from core.config_manager import ConfigManager
from core.compress import LibraryCompressor
from core.session_manager import SessionManager
from core import models_store
from core import i18n
from core import system_utils, library, log_buffer, favorites, playlists, watched, tags, filenames
from core.names import url_path_username
from core.nvenc_worker import (
    CODECS, MAX_PARTS_ATTEMPTS, MAX_RENDER_ATTEMPTS, output_candidates,
    read_parts_attempts, read_render_attempts,
)
from core.fmp4_fix import init_resolution


HTML_TEMPLATE = """<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>StreamRecorder — Panel</title>
  <style>
    :root {
      --model-thumb-w: 96px;
    }
    * { box-sizing: border-box; }
    body {
      font-family: system-ui, -apple-system, sans-serif;
      background: #0f1115;
      color: #e6e8ef;
      margin: 0;
      padding: clamp(10px, 1.2vw, 28px) clamp(12px, 1.6vw, 36px);
    }
    html {
      /* Escala el texto con el ancho de la ventana */
      font-size: clamp(14px, 0.45vw + 8px, 19px);
    }
    .wrap {
      width: 100%;
      margin: 0 auto;
    }
    .top-bar {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      margin-bottom: 14px;
      flex-wrap: wrap;
    }
    h1 {
      margin: 0;
      font-size: 1.25rem;
      font-weight: 700;
    }
    h2 {
      margin: 0 0 10px 0;
      font-size: 1.02rem;
      font-weight: 600;
    }
    .top-controls {
      display: flex;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
    }
    .top-grid {
      display: grid;
      grid-template-columns: minmax(280px, 0.8fr) minmax(0, 2fr);
      gap: 16px;
      align-items: start;
      margin-bottom: 16px;
    }
    @media (max-width: 1100px) {
      .top-grid {
        grid-template-columns: 1fr;
      }
    }
    @media (max-width: 820px) {
      .top-grid {
        grid-template-columns: 1fr;
      }
    }
    .card {
      background: #181b22;
      border: 1px solid #282d38;
      border-radius: 10px;
      padding: 14px 16px;
    }
    input, select, button {
      padding: 7px 10px;
      border-radius: 6px;
      border: 1px solid #343b4a;
      background: #101318;
      color: #fff;
      font-size: 0.88rem;
    }
    input[type="range"] {
      padding: 0;
      accent-color: #3182ce;
      cursor: pointer;
      width: 130px;
    }
    button {
      background: #2b6cb0;
      border-color: #3182ce;
      cursor: pointer;
      font-weight: 600;
    }
    button:hover {
      background: #3182ce;
    }
    button.secondary {
      background: #202530;
      border-color: #343b4a;
      font-weight: 500;
    }
    button.secondary:hover {
      background: #293040;
    }
    .msg-warn {
      background: #3b2b12;
      border: 1px solid #b7791f;
      color: #fbd38d;
      padding: 9px 12px;
      border-radius: 8px;
      margin-bottom: 12px;
      font-size: 0.9rem;
    }
    .msg-ok {
      background: #143324;
      border: 1px solid #2f855a;
      color: #9ae6b4;
      padding: 9px 12px;
      border-radius: 8px;
      margin-bottom: 12px;
      font-size: 0.9rem;
    }
    .section-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      margin-bottom: 10px;
      flex-wrap: wrap;
    }
    .section-header h2 {
      margin: 0;
    }
    .header-actions {
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
    }
    .count-pill {
      font-size: 0.78rem;
      font-weight: 700;
      padding: 2px 9px;
      border-radius: 999px;
      background: #222733;
      color: #dce2ee;
      border: 1px solid #323949;
    }
    .slider-control {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      font-size: 0.8rem;
      color: #a9b1c1;
      background: #12151b;
      border: 1px solid #232833;
      padding: 4px 10px;
      border-radius: 8px;
    }
    .slider-val {
      font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
      color: #dce2ee;
      font-size: 0.76rem;
      min-width: 42px;
      text-align: right;
    }
    .scroll-box {
      max-height: clamp(260px, 42vh, 760px);
      overflow-y: auto;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 0.84rem;
    }
    th, td {
      text-align: left;
      padding: 6px 7px;
      border-bottom: 1px solid #252a34;
      vertical-align: middle;
    }
    th {
      color: #a9b1c1;
      font-weight: 600;
      position: sticky;
      top: 0;
      background: #181b22;
      z-index: 1;
    }
    .thumb-col {
      width: 6.2rem;
    }
    .thumb-box {
      width: 5.6rem;
      height: 3.15rem;
      border-radius: 6px;
      overflow: hidden;
      background: #101318;
      border: 1px solid #2a303d;
      display: flex;
      align-items: center;
      justify-content: center;
    }
    .thumb-box img {
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
      transition: transform 0.2s ease;
    }
    .thumb-box img:hover {
      transform: scale(1.06);
    }
    .thumb-empty {
      font-size: 0.7rem;
      color: #7c8596;
    }
    .model-thumb {
      width: var(--model-thumb-w);
      aspect-ratio: 16 / 9;
      border-radius: 6px;
      overflow: hidden;
      background: #101318;
      border: 1px solid #2a303d;
      flex-shrink: 0;
      display: flex;
      align-items: center;
      justify-content: center;
    }
    .model-thumb img {
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
      transition: transform 0.2s ease;
    }
    .model-thumb img:hover {
      transform: scale(1.05);
    }
    .session-cell {
      max-width: 0;
      width: 100%;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
      font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
      font-size: 0.8rem;
    }
    .num-col, th.num-col {
      white-space: nowrap;
      text-align: right;
    }
    .nvenc-list {
      display: flex;
      flex-direction: column;
      gap: 10px;
    }
    .nvenc-item {
      background: #12151b;
      border: 1px solid #232833;
      border-radius: 8px;
      padding: 8px 10px;
    }
    .nvenc-item.is-working {
      background: #131c29;
      border-color: #2b6cb0;
      box-shadow: inset 3px 0 0 #4299e1;
    }
    .nvenc-top {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      margin-bottom: 5px;
      font-size: 0.82rem;
    }
    .nvenc-name {
      font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
      flex: 1;
      min-width: 0;
    }
    .nvenc-pct {
      font-weight: 700;
      color: #90cdf4;
      white-space: nowrap;
      font-size: 0.78rem;
    }
    .nvenc-pct.queued {
      color: #9aa2b1;
      font-weight: 600;
    }
    .nvenc-meta {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      margin-bottom: 6px;
      font-size: 0.75rem;
      color: #9aa2b1;
      flex-wrap: wrap;
    }
    .nvenc-elapsed-active {
      color: #9ae6b4;
      font-weight: 600;
    }
    .progress-track {
      width: 100%;
      height: 8px;
      background: #212632;
      border-radius: 999px;
      overflow: hidden;
    }
    .progress-fill {
      height: 100%;
      background: linear-gradient(90deg, #2b6cb0, #4299e1);
      border-radius: 999px;
      transition: width 0.35s ease;
    }
    .progress-indeterminate {
      width: 45%;
      height: 100%;
      background: linear-gradient(90deg, #2b6cb0, #63b3ed, #2b6cb0);
      border-radius: 999px;
      animation: slidebar 1.4s ease-in-out infinite;
    }
    .progress-waiting {
      width: 0%;
      height: 100%;
      background: #333b4d;
    }
    @keyframes slidebar {
      0% { transform: translateX(-100%); }
      100% { transform: translateX(300%); }
    }
    .platform-groups {
      display: flex;
      flex-direction: column;
      gap: 16px;
    }
    .platform-group {
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .platform-header {
      display: flex;
      align-items: center;
      gap: 8px;
      padding-bottom: 5px;
      border-bottom: 1px solid #262c38;
    }
    .platform-title {
      font-size: 0.86rem;
      font-weight: 700;
      letter-spacing: 0.06em;
      text-transform: uppercase;
      color: #cbd5e1;
    }
    .platform-count {
      font-size: 0.74rem;
      font-weight: 600;
      padding: 1px 7px;
      border-radius: 999px;
      background: #202530;
      color: #9aa2b1;
      border: 1px solid #2e3545;
    }
    .models-grid {
      display: grid;
      /* el ancho mínimo crece con la miniatura para que nada se solape */
      grid-template-columns: repeat(auto-fill, minmax(min(100%, calc(var(--model-thumb-w) + 270px)), 1fr));
      gap: 10px 14px;
    }
    .model-item {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      padding: 7px 10px;
      border-radius: 8px;
      background: #12151b;
      border: 1px solid #232833;
      font-size: 0.86rem;
    }
    .model-left {
      display: flex;
      align-items: center;
      gap: 10px;
      min-width: 0;
      flex: 1;
    }
    .model-main {
      min-width: 0;
      flex: 1;
      overflow: hidden;
      display: flex;
      flex-direction: column;
      gap: 2px;
    }
    .model-user {
      font-weight: 600;
      color: #f0f2f7;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .model-meta {
      font-size: 0.76rem;
      color: #9aa2b1;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .badge {
      font-size: 0.75rem;
      font-weight: 600;
      padding: 3px 8px;
      border-radius: 999px;
      white-space: nowrap;
      flex-shrink: 0;
    }
    .badge-live {
      background: rgba(47, 133, 90, 0.22);
      color: #9ae6b4;
      border: 1px solid rgba(72, 187, 120, 0.45);
    }
    .badge-idle {
      background: rgba(154, 162, 177, 0.12);
      color: #b4bccb;
      border: 1px solid rgba(154, 162, 177, 0.22);
    }
    .muted {
      color: #9aa2b1;
      font-size: 0.84rem;
    }
    form.row {
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
    }
    label.auto-lbl {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      font-size: 0.84rem;
      color: #cbd2df;
      cursor: pointer;
    }
    .tabs {
      display: flex;
      gap: 6px;
      border-bottom: 1px solid #282d38;
      margin-bottom: 16px;
    }
    .tab-btn {
      background: transparent;
      border: 1px solid transparent;
      border-bottom: none;
      border-radius: 8px 8px 0 0;
      color: #a9b1c1;
      padding: 9px 18px;
      font-size: 0.95rem;
      font-weight: 600;
      margin-bottom: -1px;
    }
    .tab-btn:hover { background: #181b22; color: #e6e8ef; }
    .tab-btn.active {
      background: #181b22;
      border-color: #282d38;
      color: #fff;
      box-shadow: inset 0 2px 0 #3182ce;
    }
    .tab-count {
      font-size: 0.75rem;
      background: #222733;
      border: 1px solid #323949;
      border-radius: 999px;
      padding: 1px 8px;
      margin-left: 6px;
      color: #dce2ee;
    }
    .tab-panel { display: none; }
    .tab-panel.active { display: block; }
    .rec-control {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 14px;
      flex-wrap: wrap;
      margin-bottom: 16px;
    }
    .rec-control.on { border-color: rgba(72, 187, 120, 0.55); box-shadow: inset 3px 0 0 #48bb78; }
    .rec-control.off { border-color: #4a5160; box-shadow: inset 3px 0 0 #718096; }
    .rec-state { display: flex; align-items: center; gap: 10px; font-size: 1rem; font-weight: 600; }
    .rec-dot { width: 12px; height: 12px; border-radius: 50%; background: #718096; flex-shrink: 0; }
    .rec-control.on .rec-dot { background: #e53e3e; box-shadow: 0 0 0 4px rgba(229, 62, 62, 0.25); animation: recpulse 1.6s infinite; }
    @keyframes recpulse { 50% { box-shadow: 0 0 0 7px rgba(229, 62, 62, 0.08); } }
    .rec-sub { font-weight: 400; color: #9aa2b1; font-size: 0.85rem; margin-top: 2px; }
    button.btn-start { background: #2f855a; border-color: #38a169; padding: 9px 18px; font-size: 0.95rem; }
    button.btn-start:hover { background: #38a169; }
    button.btn-stop { background: #9b2c2c; border-color: #c53030; padding: 9px 18px; font-size: 0.95rem; }
    button.btn-stop:hover { background: #c53030; }
    .disk-pills { display: inline-flex; gap: 6px; flex-wrap: wrap; }
    .disk-pill {
      font-size: 0.78rem;
      padding: 3px 9px;
      border-radius: 999px;
      background: #1a2230;
      border: 1px solid #2c3a52;
      color: #bcd0ee;
      white-space: nowrap;
    }
    .disk-pill.warn { background: #3b2b12; border-color: #b7791f; color: #fbd38d; }
    .disk-pill.low { background: #3d1717; border-color: #c53030; color: #feb2b2; }
    .model-right { display: flex; flex-direction: column; align-items: flex-end; gap: 4px; flex-shrink: 0; }
    .model-actions { display: flex; gap: 2px; }
    .model-actions form { margin: 0; }
    .icon-btn {
      background: transparent;
      border: 1px solid transparent;
      color: #7f8899;
      padding: 4px 5px;
      line-height: 0;
      border-radius: 6px;
    }
    .icon-btn:hover { background: #232a37; color: #e6e8ef; border-color: #343b4a; }
    .icon-btn.on { color: #f6c453; }
    .icon-btn.danger:hover { color: #fc8181; border-color: #742a2a; background: #2a1515; }
    .model-item.is-paused { opacity: 0.55; }
    .model-item.is-paused:hover { opacity: 1; }
    .badge-paused {
      background: rgba(183, 121, 31, 0.15);
      color: #f6c453;
      border: 1px solid rgba(183, 121, 31, 0.4);
    }
    .settings-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(340px, 1fr));
      gap: 16px;
      align-items: start;
    }
    .settings-grid .card h2 { margin-bottom: 14px; }
    .field { display: flex; flex-direction: column; gap: 6px; margin-bottom: 16px; font-size: 0.9rem; }
    .field .inline { display: inline-flex; align-items: center; gap: 8px; color: #a9b1c1; }
    .field input[type="number"] { width: 6.5em; }
    .field select { align-self: flex-start; }
    .field small, .settings-grid small { color: #8a93a4; font-size: 0.78rem; line-height: 1.4; }
    .check { display: flex; align-items: flex-start; gap: 8px; margin-bottom: 12px; font-size: 0.9rem; cursor: pointer; }
    .check input { margin-top: 3px; }
    .check.disabled { opacity: 0.5; cursor: default; }
    .settings-actions { grid-column: 1 / -1; }
    .settings-actions button { padding: 9px 22px; font-size: 0.95rem; }
    .age-ok { color: #9ae6b4; }
    .age-warn { color: #fbd38d; }
    .age-bad { color: #fc8181; font-weight: 700; }
    .badge-blocked {
      background: rgba(197, 48, 48, 0.15);
      color: #feb2b2;
      border: 1px solid rgba(197, 48, 48, 0.4);
      cursor: help;
    }
    .tab-count.tab-err-0 { opacity: 0.5; }
    .tab-count:not(.tab-err-0)[class*="tab-err-"] { background: #742a2a; border-color: #c53030; color: #fff; }
    .log-box {
      font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
      font-size: 0.8rem;
      max-height: calc(100vh - 260px);
      min-height: 300px;
      overflow-y: auto;
      background: #0c0e12;
      border: 1px solid #232833;
      border-radius: 8px;
      padding: 8px 10px;
    }
    .log-line { white-space: pre-wrap; word-break: break-word; padding: 1px 0; color: #c3cad6; }
    .log-t { color: #5f6b7d; margin-right: 10px; }
    .log-line.lv-error { color: #feb2b2; }
    .log-line.lv-warn { color: #fbd38d; }
    .log-box.only-issues .lv-info { display: none; }
    .warn-note { font-size: 0.8rem; color: #fbd38d; background: #2a2012; border: 1px solid #5c4419; border-radius: 6px; padding: 8px 10px; margin: 0 0 14px 0; line-height: 1.45; }
    .clean-preview { font-size: 0.8rem; color: #9aa2b1; background: #12151b; border: 1px solid #232833; border-radius: 6px; padding: 8px 10px; line-height: 1.5; word-break: break-all; }
    .clean-preview.danger { color: #feb2b2; border-color: #742a2a; background: #1f1212; }
    .model-filter { width: 200px; padding: 6px 10px; }
    .lib-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 12px; }
    .lib-item { background: #12151b; border: 1px solid #232833; border-radius: 8px; overflow: hidden; display: flex; flex-direction: column; }
    .lib-thumb { aspect-ratio: 16 / 9; background: #0c0e12; display: flex; align-items: center; justify-content: center; position: relative; overflow: hidden; }
    .lib-thumb img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; display: block; }
    .lib-info { padding: 8px 10px 4px; display: flex; flex-direction: column; gap: 2px; min-width: 0; font-size: 0.86rem; }
    .lib-actions { display: flex; gap: 2px; padding: 0 6px 6px; justify-content: flex-end; }
    .lib-actions .icon-btn { font-size: 0.95rem; line-height: 1; padding: 5px 7px; }
    .hist-table td, .hist-table th { font-size: 0.82rem; }
    .hist-ok { color: #9ae6b4; font-weight: 700; }
    .hist-bad { color: #fc8181; font-weight: 700; }
    .player-overlay { position: fixed; inset: 0; background: rgba(5, 6, 9, 0.88); z-index: 100; display: flex; align-items: center; justify-content: center; padding: 2vh 2vw; }
    .player-overlay[hidden] { display: none; }
    .player-box { width: min(1600px, 100%); max-height: 100%; display: flex; flex-direction: column; background: #12151b; border: 1px solid #2a303d; border-radius: 10px; overflow: hidden; }
    .player-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 10px 14px; border-bottom: 1px solid #232833; }
    .player-title { min-width: 0; display: flex; flex-direction: column; gap: 2px; }
    .player-tools { display: flex; align-items: center; gap: 4px; flex-shrink: 0; }
    .player-tools .icon-btn { font-size: 1.05rem; line-height: 1; padding: 6px 8px; color: #c3cad6; }
    .player-tools select { padding: 4px 6px; }
    .player-stage { position: relative; background: #000; display: flex; align-items: center; justify-content: center; min-height: 200px; }
    .player-stage video { width: 100%; max-height: calc(96vh - 120px); display: block; background: #000; }
    .player-error { position: absolute; inset: 0; display: flex; flex-direction: column; gap: 14px; align-items: center; justify-content: center; text-align: center; padding: 30px; color: #fbd38d; background: #0c0e12; }
    .player-error[hidden] { display: none; }
    .player-foot { padding: 6px 14px; font-size: 0.75rem; border-top: 1px solid #232833; }
    .lib-thumb { cursor: pointer; }
    .lib-thumb::after { content: "▶"; position: absolute; font-size: 2rem; color: #fff; opacity: 0; transition: opacity .15s; text-shadow: 0 2px 8px #000; }
    .lib-thumb:hover::after { opacity: 0.9; }
    .hist-play { padding: 2px 6px; }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="top-bar">
      <h1>StreamRecorder — Estado y Modelos</h1>
      <div class="top-controls">
        <span class="disk-pills" data-live="disk">__DISK_PILLS__</span>
        <label class="auto-lbl">
          <input type="checkbox" id="autoRefreshToggle" checked />
          Auto-actualizar (4s)
        </label>
        <button type="button" class="secondary" id="refreshNow">Actualizar ahora</button>
      </div>
    </div>

    <div data-live="banner">__BANNER__</div>

    <nav class="tabs">
      <button type="button" class="tab-btn" data-tab="rec">Grabación <span class="tab-count" data-live="cnt-rec">__ACTIVE_COUNT__</span></button>
      <button type="button" class="tab-btn" data-tab="render">Renderizado <span class="tab-count" data-live="cnt-render">__QUEUE_COUNT__</span></button>
      <button type="button" class="tab-btn" data-tab="library">Biblioteca</button>
      <button type="button" class="tab-btn" data-tab="log">Registro <span class="tab-count tab-err-__LOG_ERRORS__" data-live="cnt-log">__LOG_ERRORS__</span></button>
      <button type="button" class="tab-btn" data-tab="settings">Ajustes</button>
    </nav>

    <section class="tab-panel" id="tab-rec">
      <div data-live="recctl">__REC_CONTROL__</div>

      <div class="top-grid">
        <div class="card add-card">
          <h2>Añadir modelo o enlace</h2>
          <form class="row" method="post" action="/add">
            <input type="text" id="rawInputField" name="raw_input" placeholder="https://chaturbate.com/usuario o usuario" style="flex:1; min-width:190px;" required />
            <select name="platform">
              <option value="Chaturbate">Chaturbate</option>
              <option value="Stripchat">Stripchat</option>
              <option value="AmateurTV">AmateurTV</option>
              <option value="CamSoda">CamSoda</option>
            </select>
            <button type="submit">Añadir</button>
          </form>
          <p class="muted" style="margin: 10px 0 0 0;">
            Si pegas una URL completa, se detecta la plataforma automáticamente. Si ya está en <code>models.db</code>, te avisará.
          </p>
        </div>

        <div class="card">
          <div class="section-header">
            <h2>Grabando</h2>
            <span class="count-pill" data-live="cnt-rec2">__ACTIVE_COUNT__</span>
          </div>
          <div class="scroll-box">
            <table>
              <thead>
                <tr>
                  <th class="thumb-col">Vista</th>
                  <th>Sesión</th>
                  <th class="num-col">V / A</th>
                  <th class="num-col">MB</th>
                  <th class="num-col" title="Tiempo desde el último segmento recibido">Último</th>
                </tr>
              </thead>
              <tbody data-live="rows">__ACTIVE_ROWS__</tbody>
            </table>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="section-header">
          <h2>Modelos / URLs vigiladas (<span data-live="mtotal">__TOTAL_MODELS__</span>)</h2>
          <div class="header-actions">
          <input type="search" id="modelFilter" class="model-filter" placeholder="Buscar modelo…" />
          <label class="slider-control" for="modelThumbSlider">
            <span>Miniatura:</span>
            <input type="range" id="modelThumbSlider" min="64" max="180" step="4" value="96" />
            <span class="slider-val" id="modelThumbVal">96px</span>
          </label>
          </div>
        </div>
        <div class="platform-groups" data-live="models">__MODEL_GROUPS__</div>
      </div>
    </section>

    <section class="tab-panel" id="tab-render">
      <div class="card">
        <div class="section-header">
          <h2>Cola de render</h2>
          <div class="header-actions">
            <form method="post" action="/recover-temp" style="margin:0;">
              <button type="submit" class="secondary">Buscar temporales</button>
            </form>
            <span class="count-pill" data-live="cnt-render2">__QUEUE_COUNT__</span>
          </div>
        </div>
        <p class="muted" style="margin: 0 0 6px 0;">
          El renderizado funciona siempre, aunque la vigilancia esté detenida. Las sesiones sin renderizar de la carpeta temporal se encolan solas cada 45 s, o al pulsar <b>Buscar temporales</b>.
        </p>
        <div data-live="merge">__MERGE_INFO__</div>
        <div class="render-list nvenc-list" data-live="nvenc">__NVENC_ITEMS__</div>
      </div>
      <div class="card" style="margin-top:16px;">
        <div class="section-header"><h2>Terminados recientemente</h2></div>
        <div data-live="history">__RENDER_HISTORY__</div>
      </div>
    </section>

    <section class="tab-panel" id="tab-library">
      <div class="card">
        <div class="section-header">
          <h2>Biblioteca <span class="muted" id="libSummary"></span></h2>
          <div class="header-actions">
            <input type="search" id="libFilter" class="model-filter" placeholder="Filtrar por modelo…" />
            <button type="button" class="secondary" id="libReload">Actualizar</button>
          </div>
        </div>
        <div id="libGrid" class="lib-grid"><div class="muted">Cargando tus vídeos…</div></div>
        <div style="margin-top:12px;"><button type="button" class="secondary" id="libMore" hidden>Mostrar más</button></div>
      </div>
    </section>

    <section class="tab-panel" id="tab-log">
      <div class="card">
        <div class="section-header">
          <h2>Registro (lo más reciente arriba)</h2>
          <div class="header-actions">
            <label class="auto-lbl"><input type="checkbox" id="logOnlyIssues" /> Solo avisos y errores</label>
          </div>
        </div>
        <div class="log-box" id="logBox" data-live="log">__LOG_LINES__</div>
      </div>
    </section>

    <section class="tab-panel" id="tab-settings">
      __SETTINGS_FORM__
    </section>
  </div>

  <div class="player-overlay" id="player" hidden>
    <div class="player-box">
      <div class="player-head">
        <div class="player-title">
          <div id="plTitle" class="model-user"></div>
          <div id="plMeta" class="model-meta"></div>
        </div>
        <div class="player-tools">
          <select id="plSpeed" title="Velocidad">
            <option value="0.5">0.5x</option><option value="1" selected>1x</option><option value="1.25">1.25x</option>
            <option value="1.5">1.5x</option><option value="2">2x</option><option value="3">3x</option>
          </select>
          <button type="button" class="icon-btn" id="plPrev" title="Anterior (P)">&#9198;</button>
          <button type="button" class="icon-btn" id="plNext" title="Siguiente (N)">&#9197;</button>
          <button type="button" class="icon-btn" id="plFolder" title="Mostrar en la carpeta">&#128193;</button>
          <button type="button" class="icon-btn" id="plExternal" title="Abrir en el reproductor de Windows">&#8599;</button>
          <button type="button" class="icon-btn danger" id="plDelete" title="Borrar vídeo">&#128465;</button>
          <button type="button" class="icon-btn" id="plClose" title="Cerrar (Esc)">&#10005;</button>
        </div>
      </div>
      <div class="player-stage">
        <video id="plVideo" controls preload="metadata"></video>
        <div class="player-error" id="plError" hidden>
          <div>Este vídeo no se puede reproducir dentro de la app (probablemente es H.265 y Windows no tiene las <i>Extensiones de vídeo HEVC</i>).</div>
          <button type="button" id="plErrorExternal">Abrir en el reproductor de Windows</button>
        </div>
      </div>
      <div class="player-foot muted">Espacio: pausa · ←/→: ±10 s · ↑/↓: volumen · F: pantalla completa · N/P: siguiente/anterior · Esc: cerrar</div>
    </div>
  </div>

  <script>
    (function () {
      const toggle = document.getElementById("autoRefreshToggle");
      const inputEl = document.getElementById("rawInputField");
      const refreshKey = "sr_panel_autorefresh";
      const savedRefresh = localStorage.getItem(refreshKey);
      if (savedRefresh !== null) {
        toggle.checked = savedRefresh === "1";
      }
      toggle.addEventListener("change", () => {
        localStorage.setItem(refreshKey, toggle.checked ? "1" : "0");
      });

      const slider = document.getElementById("modelThumbSlider");
      const sliderVal = document.getElementById("modelThumbVal");
      const thumbKey = "sr_model_thumb_width";
      const applyThumbWidth = (px) => {
        const clamped = Math.max(64, Math.min(180, Number(px) || 96));
        document.documentElement.style.setProperty("--model-thumb-w", `${clamped}px`);
        slider.value = String(clamped);
        sliderVal.textContent = `${clamped}px`;
      };
      const savedThumb = localStorage.getItem(thumbKey);
      applyThumbWidth(savedThumb ? Number(savedThumb) : 96);
      slider.addEventListener("input", () => {
        applyThumbWidth(slider.value);
        localStorage.setItem(thumbKey, String(slider.value));
      });

      const tabKey = "sr_panel_tab";
      const showTab = (name) => {
        if (!["rec", "render", "library", "log", "settings"].includes(name)) name = "rec";
        document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
        document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === "tab-" + name));
        localStorage.setItem(tabKey, name);
        if (name === "library" && typeof loadLibrary === "function") loadLibrary();
      };
      document.querySelectorAll(".tab-btn").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
      const urlTab = new URLSearchParams(location.search).get("tab");
      showTab(urlTab || localStorage.getItem(tabKey) || "rec");
      const onSettings = () => localStorage.getItem(tabKey) === "settings";

      // Registro: filtro persistente
      const logOnly = document.getElementById("logOnlyIssues");
      const logBox = document.getElementById("logBox");
      const applyLogFilter = () => logBox.classList.toggle("only-issues", logOnly.checked);
      logOnly.checked = localStorage.getItem("sr_log_only") === "1";
      applyLogFilter();
      logOnly.addEventListener("change", () => { localStorage.setItem("sr_log_only", logOnly.checked ? "1" : "0"); applyLogFilter(); });

      // Ajustes: vista previa de la limpieza automática
      const cleanDays = document.getElementById("cleanDays");
      const cleanGb = document.getElementById("cleanGb");
      const cleanPreview = document.getElementById("cleanPreview");
      let lastPreview = { count: 0 };
      let previewTimer = null;
      const runPreview = async () => {
        const d = Number(cleanDays.value) || 0, g = Number(cleanGb.value) || 0;
        if (d <= 0 && g <= 0) { cleanPreview.textContent = "Limpieza desactivada."; cleanPreview.className = "clean-preview"; lastPreview = { count: 0 }; return; }
        cleanPreview.textContent = "Calculando…";
        try {
          const r = await fetch(`/cleanup/preview?days=${d}&gb=${g}`);
          lastPreview = await r.json();
          if (!lastPreview.count) {
            cleanPreview.textContent = "Con estos valores no se borraría ningún vídeo ahora mismo.";
            cleanPreview.className = "clean-preview";
          } else {
            cleanPreview.innerHTML = `<b>Se borrarían ${lastPreview.count} vídeo(s) (${lastPreview.gb} GB)</b><br>` +
              lastPreview.examples.map((e) => e.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]))).join("<br>") +
              (lastPreview.count > lastPreview.examples.length ? "<br>…" : "");
            cleanPreview.className = "clean-preview danger";
          }
        } catch (e) { cleanPreview.textContent = "No se pudo calcular la vista previa."; }
      };
      [cleanDays, cleanGb].forEach((el) => el && el.addEventListener("input", () => { clearTimeout(previewTimer); previewTimer = setTimeout(runPreview, 400); }));
      if (cleanDays) runPreview();

      // Ajustes: vista previa del nombre del vídeo final
      const filenameTemplate = document.getElementById("filenameTemplate");
      const filenamePreview = document.getElementById("filenamePreview");
      const pad2 = (n) => String(n).padStart(2, "0");
      const tzLabel = () => {
        const m = -new Date().getTimezoneOffset(), a = Math.abs(m);
        return (m >= 0 ? "+" : "-") + pad2(Math.floor(a / 60)) + "_" + pad2(a % 60);
      };
      const updateFilenamePreview = () => {
        if (!filenameTemplate || !filenamePreview) return;
        const d = new Date();
        const date = `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
        const hms = `${pad2(d.getHours())}_${pad2(d.getMinutes())}_${pad2(d.getSeconds())}`;
        const values = {
          "{model_username}": "model1294", "{Platform}": "STRIPCHAT", "{platform}": "Stripchat",
          "{DateTime}": `${date}T${hms}${tzLabel()}`, "{Date}": date, "{Time}": hms,
        };
        let name = (filenameTemplate.value || "").trim();
        for (const [k, v] of Object.entries(values)) name = name.split(k).join(v);
        if (!name) name = `model1294-Stripchat-${date}T${hms}${tzLabel()}`;
        const bad = (c) => c.charCodeAt(0) < 32 || c.charCodeAt(0) === 127 || c.charCodeAt(0) === 92 || '<>:"/|?*'.includes(c);
        name = name.split("").map((c) => bad(c) ? "_" : c).join("").replace(/[ .]+$/, "");
        if (!name.toLowerCase().endsWith(".mp4")) name += ".mp4";
        filenamePreview.textContent = "Ejemplo: " + name;
        filenamePreview.className = "clean-preview";
      };
      if (filenameTemplate) {
        filenameTemplate.addEventListener("input", updateFilenamePreview);
        updateFilenamePreview();
      }
      const settingsForm = document.getElementById("settingsForm");
      if (settingsForm) settingsForm.addEventListener("submit", (ev) => {
        if (ev.submitter && ev.submitter.getAttribute("formaction")) return;  // p. ej. "Probar aviso"
        if (lastPreview.count > 0 && !confirm(`La limpieza automática borrará ${lastPreview.count} vídeo(s) (${lastPreview.gb} GB) de forma permanente. ¿Guardar?`)) ev.preventDefault();
      });

      // ---------- Buscador de modelos
      const modelFilter = document.getElementById("modelFilter");
      const applyModelFilter = () => {
        const q = modelFilter.value.trim().toLowerCase();
        document.querySelectorAll(".platform-group").forEach((g) => {
          let visible = 0;
          g.querySelectorAll(".model-item").forEach((it) => {
            const show = !q || (it.dataset.user || "").includes(q);
            it.style.display = show ? "" : "none";
            if (show) visible++;
          });
          g.style.display = visible ? "" : "none";
        });
      };
      modelFilter.value = sessionStorage.getItem("sr_model_filter") || "";
      modelFilter.addEventListener("input", () => { sessionStorage.setItem("sr_model_filter", modelFilter.value); applyModelFilter(); });
      applyModelFilter();

      // ---------- Biblioteca
      const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
      const libGrid = document.getElementById("libGrid");
      const libFilter = document.getElementById("libFilter");
      const libSummary = document.getElementById("libSummary");
      const libMore = document.getElementById("libMore");
      let libLimit = 60, libTimer = null, libItems = [];

      // ---------- Reproductor interno
      const pl = {
        box: document.getElementById("player"), video: document.getElementById("plVideo"),
        title: document.getElementById("plTitle"), meta: document.getElementById("plMeta"),
        speed: document.getElementById("plSpeed"), error: document.getElementById("plError"),
        list: [], idx: 0, saveTimer: null,
      };
      const libAction = async (p, action) => {
        const r = await fetch("/library/action", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ p, action }) });
        return r.json().catch(() => ({ ok: false }));
      };
      const posKey = (p) => "sr_pos:" + p;
      const savePos = () => {
        const v = pl.video, it = pl.list[pl.idx];
        if (!it || !v.duration) return;
        try {
          if (v.currentTime > 5 && v.currentTime < v.duration - 10) localStorage.setItem(posKey(it.p), String(Math.floor(v.currentTime)));
          else localStorage.removeItem(posKey(it.p));
        } catch (e) {}
      };
      const loadItem = (i) => {
        if (!pl.list.length) return;
        savePos();
        pl.idx = (i + pl.list.length) % pl.list.length;
        const it = pl.list[pl.idx];
        pl.error.hidden = true;
        pl.title.textContent = it.user || it.name;
        pl.meta.textContent = [it.platform, it.date, it.duration, it.size, `${pl.idx + 1} de ${pl.list.length}`].filter(Boolean).join(" · ");
        pl.video.src = "/library/video?p=" + encodeURIComponent(it.p);
        pl.video.playbackRate = Number(pl.speed.value);
        const resume = Number(localStorage.getItem(posKey(it.p)) || 0);
        pl.video.onloadedmetadata = () => { if (resume > 0 && resume < pl.video.duration - 10) pl.video.currentTime = resume; };
        pl.video.play().catch(() => {});
      };
      window.openPlayer = (list, i) => {
        pl.list = list; pl.box.hidden = false;
        try { pl.video.volume = Number(localStorage.getItem("sr_volume") ?? 1); } catch (e) {}
        loadItem(i);
        clearInterval(pl.saveTimer);
        pl.saveTimer = setInterval(savePos, 5000);
      };
      const closePlayer = () => {
        savePos(); clearInterval(pl.saveTimer);
        pl.video.pause(); pl.video.removeAttribute("src"); pl.video.load();
        pl.box.hidden = true;
        if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
      };
      pl.video.addEventListener("error", () => { if (pl.video.getAttribute("src")) pl.error.hidden = false; });
      pl.video.addEventListener("volumechange", () => { try { localStorage.setItem("sr_volume", String(pl.video.volume)); } catch (e) {} });
      pl.video.addEventListener("ended", () => { try { localStorage.removeItem(posKey(pl.list[pl.idx].p)); } catch (e) {} });
      pl.speed.addEventListener("change", () => { pl.video.playbackRate = Number(pl.speed.value); });
      document.getElementById("plPrev").onclick = () => loadItem(pl.idx - 1);
      document.getElementById("plNext").onclick = () => loadItem(pl.idx + 1);
      document.getElementById("plClose").onclick = closePlayer;
      document.getElementById("plFolder").onclick = () => libAction(pl.list[pl.idx].p, "folder");
      const external = () => { pl.video.pause(); libAction(pl.list[pl.idx].p, "play"); };
      document.getElementById("plExternal").onclick = external;
      document.getElementById("plErrorExternal").onclick = external;
      document.getElementById("plDelete").onclick = async () => {
        const it = pl.list[pl.idx];
        if (!confirm(`¿Borrar definitivamente "${it.name}"?`)) return;
        pl.video.pause(); pl.video.removeAttribute("src"); pl.video.load();  // soltar el archivo antes de borrarlo
        const d = await libAction(it.p, "delete");
        if (!d.ok) { alert(d.msg || "No se pudo borrar."); loadItem(pl.idx); return; }
        pl.list.splice(pl.idx, 1);
        if (typeof loadLibrary === "function" && localStorage.getItem(tabKey) === "library") loadLibrary();
        if (!pl.list.length) closePlayer(); else loadItem(pl.idx);
      };
      pl.box.addEventListener("click", (ev) => { if (ev.target === pl.box) closePlayer(); });
      document.addEventListener("keydown", (ev) => {
        if (pl.box.hidden || ["INPUT", "SELECT", "TEXTAREA"].includes(ev.target.tagName)) return;
        const v = pl.video;
        const keys = {
          " ": () => (v.paused ? v.play() : v.pause()),
          ArrowRight: () => (v.currentTime = Math.min(v.duration || 0, v.currentTime + 10)),
          ArrowLeft: () => (v.currentTime = Math.max(0, v.currentTime - 10)),
          ArrowUp: () => (v.volume = Math.min(1, v.volume + 0.1)),
          ArrowDown: () => (v.volume = Math.max(0, v.volume - 0.1)),
          f: () => (document.fullscreenElement ? document.exitFullscreen() : v.requestFullscreen()),
          n: () => loadItem(pl.idx + 1),
          p: () => loadItem(pl.idx - 1),
          Escape: () => { if (!document.fullscreenElement) closePlayer(); },
        };
        const fn = keys[ev.key] || keys[ev.key.toLowerCase()];
        if (fn) { ev.preventDefault(); fn(); }
      });

      // Reproducir desde "Terminados recientemente"
      document.addEventListener("click", (ev) => {
        const b = ev.target.closest("[data-play-p]");
        if (b) openPlayer([{ p: b.dataset.playP, name: b.dataset.name, user: b.dataset.name }], 0);
      });
      window.loadLibrary = async () => {
        libGrid.innerHTML = '<div class="muted">Cargando…</div>';
        try {
          const r = await fetch(`/library/list?limit=${libLimit}&q=${encodeURIComponent(libFilter.value.trim())}`, { cache: "no-store" });
          const d = await r.json();
          libSummary.textContent = `· ${d.total} vídeos · ${d.total_size}`;
          libMore.hidden = d.items.length >= d.matched;
          if (!d.items.length) { libGrid.innerHTML = '<div class="muted">No hay vídeos que coincidan.</div>'; return; }
          libItems = d.items;
          libGrid.innerHTML = d.items.map((v, i) => `
            <div class="lib-item">
              <div class="lib-thumb" data-open="${i}"><img loading="lazy" src="/library/thumb?p=${encodeURIComponent(v.p)}" alt="" onerror="this.replaceWith(Object.assign(document.createElement('span'),{className:'thumb-empty',textContent:'Sin vista previa'}))" /></div>
              <div class="lib-info">
                <div class="model-user" title="${esc(v.name)}">${esc(v.user)}</div>
                <div class="model-meta">${esc(v.platform)} · ${esc(v.date)}</div>
                <div class="model-meta">${esc(v.duration)} · ${esc(v.size)}</div>
              </div>
              <div class="lib-actions">
                <button type="button" class="icon-btn" data-open="${i}" title="Reproducir aquí">&#9654;</button>
                <button type="button" class="icon-btn" data-act="play" data-p="${esc(v.p)}" title="Abrir en el reproductor de Windows">&#8599;</button>
                <button type="button" class="icon-btn" data-act="folder" data-p="${esc(v.p)}" title="Mostrar en la carpeta">&#128193;</button>
                <button type="button" class="icon-btn danger" data-act="delete" data-p="${esc(v.p)}" data-name="${esc(v.name)}" title="Borrar vídeo">&#128465;</button>
              </div>
            </div>`).join("");
        } catch (e) { libGrid.innerHTML = '<div class="muted">No se pudo cargar la biblioteca.</div>'; }
      };
      libGrid.addEventListener("click", async (ev) => {
        const opener = ev.target.closest("[data-open]");
        if (opener) { openPlayer(libItems, Number(opener.dataset.open)); return; }
        const b = ev.target.closest("button[data-act]");
        if (!b) return;
        if (b.dataset.act === "delete" && !confirm(`¿Borrar definitivamente "${b.dataset.name}"?`)) return;
        const r = await fetch("/library/action", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ p: b.dataset.p, action: b.dataset.act }) });
        const d = await r.json().catch(() => ({}));
        if (!d.ok) alert(d.msg || "No se pudo completar la acción.");
        if (b.dataset.act === "delete" && d.ok) loadLibrary();
      });
      libFilter.addEventListener("input", () => { clearTimeout(libTimer); libTimer = setTimeout(() => { libLimit = 60; loadLibrary(); }, 350); });
      document.getElementById("libReload").addEventListener("click", () => loadLibrary());
      libMore.addEventListener("click", () => { libLimit += 60; loadLibrary(); });
      if (localStorage.getItem(tabKey) === "library") loadLibrary();

      // ---------- Refresco en vivo (sin recargar la página: sin parpadeo ni saltos de scroll)
      let refreshing = false;
      const liveRefresh = async () => {
        if (refreshing) return;
        refreshing = true;
        try {
          const r = await fetch("/", { cache: "no-store" });
          if (!r.ok) return;
          const doc = new DOMParser().parseFromString(await r.text(), "text/html");
          document.querySelectorAll("[data-live]").forEach((el) => {
            const fresh = doc.querySelector(`[data-live="${el.dataset.live}"]`);
            if (!fresh) return;
            if (el.innerHTML !== fresh.innerHTML) {
              const top = el.scrollTop;
              el.innerHTML = fresh.innerHTML;
              el.scrollTop = top;
            }
            if (el.className !== fresh.className) el.className = fresh.className;
          });
          applyModelFilter();
          applyLogFilter();
          if (location.search) history.replaceState(null, "", "/");
        } catch (e) {
          /* el siguiente intento lo reintenta */
        } finally {
          refreshing = false;
        }
      };
      document.getElementById("refreshNow").addEventListener("click", liveRefresh);
      setInterval(() => {
        if (toggle.checked && document.visibilityState === "visible") liveRefresh();
      }, 4000);
    })();
  </script>
</body>
</html>
"""


_DURATION_CACHE: dict[str, tuple[int, float | None]] = {}
_NVENC_WORKING_SINCE: dict[str, float] = {}
_ENQUEUED_ORPHAN_DIRS: set[str] = set()


def forget_orphan_dir(session_dir) -> None:
    """Permite reintentar una sesión temporal cuando su render termine (bien o mal)."""
    if session_dir:
        _ENQUEUED_ORPHAN_DIRS.discard(str(Path(session_dir).resolve()).lower())


def _fallback_parse_stream_url(raw_url: str) -> tuple[str, str] | None:
    url = (raw_url or "").strip()
    if not url or url.startswith("#"):
        return None
    if not url.startswith(("http://", "https://")):
        url = f"https://{url}"
    parsed = urlparse(url)
    host = parsed.netloc.lower().removeprefix("www.")
    parts = [p for p in parsed.path.strip("/").split("/") if p]
    if not host or not parts:
        return None
    if "chaturbate.com" in host:
        return "Chaturbate", parts[0]
    if "stripchat.com" in host:
        return "Stripchat", url_path_username(parts)
    if "amateur.tv" in host:
        return "AmateurTV", url_path_username(parts)
    if "camsoda.com" in host:
        return "CamSoda", url_path_username(parts)
    clean_domain = re.sub(r"\.[^.]+$", "", host)
    return clean_domain.capitalize() or "Otros", parts[0]


def _parse_url_fn():
    try:
        from main import parse_stream_url
        if callable(parse_stream_url):
            return parse_stream_url
    except Exception:
        pass
    return _fallback_parse_stream_url


def _format_platform_heading(platform: str) -> str:
    p = platform.strip()
    return p.upper() if p else "OTROS"


def _format_duration(seconds: float | None) -> str:
    if seconds is None or seconds < 0:
        return "--:--"
    total = int(round(seconds))
    hours, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def _resolve_ffmpeg_bin(config_mgr: ConfigManager) -> str:
    cfg_path = (
        config_mgr.data.get("paths", {}).get("ffmpeg_path")
        if isinstance(config_mgr.data, dict)
        else None
    )
    if cfg_path and Path(cfg_path).exists():
        return str(cfg_path)
    return shutil.which("ffmpeg") or "ffmpeg"


def _resolve_ffprobe_bin(ffmpeg_bin: str) -> str:
    p = Path(ffmpeg_bin)
    candidate = p.with_name("ffprobe.exe" if p.suffix.lower() == ".exe" else "ffprobe")
    if candidate.exists():
        return str(candidate)
    return shutil.which("ffprobe") or "ffprobe"


def _cached_file_nonempty(path: Path | None) -> bool:
    """True si la ruta existe y no está vacía (I/O para ejecutar con asyncio.to_thread)."""
    try:
        return path is not None and path.exists() and path.stat().st_size > 0
    except OSError:
        return False


def _resolve_output_dir(config_mgr: ConfigManager, temp_root: Path) -> Path:
    paths_cfg = config_mgr.data.get("paths", {}) if isinstance(config_mgr.data, dict) else {}
    for key in ("output_dir", "recordings_dir", "save_dir", "videos_dir"):
        val = paths_cfg.get(key)
        if val:
            return Path(val)
    return temp_root.parent / "recordings"


def _session_has_final_output(session_dir: Path, output_dir: Path) -> bool:
    name = session_dir.name
    for cand in output_candidates(output_dir, name):
        try:
            if cand.exists() and cand.stat().st_size > 0:
                return True
        except OSError:
            pass
    try:
        if filenames.find_session_output(output_dir, name) is not None:
            return True
    except OSError:
        pass
    candidates = [
        *[f for f in session_dir.glob(f"{name}*.mp4") if ".rendering.tmp." not in f.name],
        *[f for f in session_dir.glob(f"{name}*.mkv") if ".rendering.tmp." not in f.name],
    ]
    if output_dir.exists():
        candidates.extend([
            *[f for f in output_dir.glob(f"{name}*.mp4") if ".rendering.tmp." not in f.name],
            *[f for f in output_dir.glob(f"{name}*.mkv") if ".rendering.tmp." not in f.name],
        ])
    return any(f.stat().st_size > 0 for f in candidates)


_SEGMENT_SUFFIXES = (".ts", ".mp4", ".m4s")


def _is_init_segment(f: Path) -> bool:
    return "_init." in f.name


def _scan_segment_dir_fast(v_dir: Path, keep: int = 120) -> tuple[list[Path], list[Path]]:
    """Últimos `keep` segmentos (sin init, por nombre) e inits, en un solo barrido de os.scandir.

    Evita crear una ruta y consultar el tamaño de decenas de miles de ficheros solo para
    quedarse con los más recientes (AmateurTV llega a generar >100k segmentos por sesión).
    """
    recent: list[tuple[str, Path]] = []
    inits: list[Path] = []
    try:
        with os.scandir(v_dir) as it:
            for entry in it:
                name = entry.name
                dot = name.rfind(".")
                if dot < 0 or name[dot:].lower() not in _SEGMENT_SUFFIXES:
                    continue
                if "_init." in name:
                    try:
                        if entry.stat().st_size > 0:
                            inits.append(Path(entry.path))
                    except OSError:
                        pass
                    continue
                if len(recent) < keep:
                    heapq.heappush(recent, (name, Path(entry.path)))
                elif name > recent[0][0]:
                    heapq.heapreplace(recent, (name, Path(entry.path)))
    except OSError:
        return [], []
    recent.sort(key=lambda item: item[0])
    segments: list[Path] = []
    for _name, path in recent:
        try:
            if path.stat().st_size > 0:
                segments.append(path)
        except OSError:
            pass
    inits.sort(key=lambda p: p.name)
    return segments, inits


def _init_and_key_for_segment(
    v_dir: Path, seg: Path, inits: list[Path] | None = None
) -> tuple[Path | None, Path | None]:
    """Inicio y clave que corresponden a un fragmento (la emisión pudo cambiar de formato).

    Con `parts.json`, cada tramo tiene su propio `init` y, si cambió la clave, su propio
    `key`. Sin manifiesto se usa el inicio único de siempre.
    """
    if inits is None:
        inits = []
        try:
            with os.scandir(v_dir) as it:
                for entry in it:
                    name = entry.name
                    dot = name.rfind(".")
                    if dot < 0 or name[dot:].lower() not in _SEGMENT_SUFFIXES or "_init." not in name:
                        continue
                    try:
                        if entry.stat().st_size > 0:
                            inits.append(Path(entry.path))
                    except OSError:
                        pass
            inits.sort(key=lambda p: p.name)
        except OSError:
            pass
    default_init = inits[0] if inits else None
    default_key = v_dir / "000000_key.bin"
    manifest = v_dir / "parts.json"
    if manifest.exists():
        try:
            parts = json.loads(manifest.read_text(encoding="utf-8")).get("parts") or []
            number = int(seg.stem)
            chosen = None
            for item in parts:
                if int(item.get("first") or 0) <= number:
                    chosen = item
            if chosen:
                init = v_dir / str(chosen.get("init") or "")
                if "key" in chosen:
                    key_name = chosen.get("key")
                    key = v_dir / str(key_name) if key_name else None
                else:
                    key = default_key
                if init.is_file() and init.stat().st_size > 0:
                    return init, key if key is not None and key.is_file() else None
        except (OSError, ValueError, TypeError):
            pass
    return default_init, default_key if default_key.exists() else None


def _segment_summary(video_segments: int, audio_segments: int) -> str:
    """Texto legible de los segmentos descargados: 'Vídeo 167 · Audio 167'."""
    if audio_segments:
        return i18n.tr("Vídeo {v} · Audio {a}", v=video_segments, a=audio_segments)
    return i18n.tr("Vídeo {v}", v=video_segments)


def segment_stats(seg_dir: Path) -> tuple[int, int, float]:
    """(trozos sin contar el de inicio, bytes de todos, fecha del más reciente) de una carpeta video/ o audio/.
    Usa os.scandir: en Windows el tamaño y la fecha vienen con el listado de la carpeta, sin consultar
    archivo por archivo (con decenas de miles de trozos, consultarlos uno a uno tardaba decenas de segundos)."""
    count, size, newest = 0, 0, 0.0
    try:
        with os.scandir(seg_dir) as it:
            for e in it:
                name = e.name
                dot = name.rfind(".")
                if dot < 0 or name[dot:].lower() not in _SEGMENT_SUFFIXES:
                    continue
                try:
                    st = e.stat()
                except OSError:
                    continue
                size += st.st_size
                if st.st_mtime > newest:
                    newest = st.st_mtime
                if "_init." not in name:
                    count += 1
    except OSError:
        pass
    return count, size, newest


def _segment_files(seg_dir: Path, include_init: bool = False) -> list[Path]:
    """Segmentos descargados (.ts o fMP4 .mp4/.m4s) de una carpeta video/ o audio/."""
    if not seg_dir.exists():
        return []
    out = []
    for f in seg_dir.iterdir():
        if not f.is_file() or f.suffix.lower() not in _SEGMENT_SUFFIXES:
            continue
        if not include_init and _is_init_segment(f):
            continue
        out.append(f)
    return out


def cleanup_partial_renders(session_dir: Path) -> None:
    for tmp_file in session_dir.glob("*.rendering.tmp.*"):
        tmp_file.unlink(missing_ok=True)


def _has_moov_box(path: Path) -> bool:
    """True si el MP4 tiene una caja de nivel superior `moov` (recorre cabeceras, sin leerlo entero)."""
    try:
        total = path.stat().st_size
        with open(path, "rb") as fh:
            pos = 0
            while pos + 8 <= total:
                fh.seek(pos)
                header = fh.read(8)
                if len(header) < 8:
                    return False
                size, typ = struct.unpack(">I4s", header)
                header_len = 8
                if size == 1:
                    ext = fh.read(8)
                    if len(ext) < 8:
                        return False
                    size = struct.unpack(">Q", ext)[0]
                    header_len = 16
                elif size == 0:
                    size = total - pos
                if size < header_len or pos + size > total:
                    return False
                if typ == b"moov":
                    return True
                pos += size
    except OSError:
        return False
    return False


def _video_session_joinable(v_dir: Path, segs: list[Path]) -> bool:
    """True si los segmentos se pueden unir: .ts autocontenidos o un inicio fMP4 con `moov`."""
    if any(f.suffix.lower() == ".ts" for f in segs):
        return True
    candidates: list[Path] = []
    try:
        for f in v_dir.iterdir():
            if not f.is_file() or f.suffix.lower() not in _SEGMENT_SUFFIXES:
                continue
            if _is_init_segment(f) or (segs and f == segs[0]):
                candidates.append(f)
    except OSError:
        return False
    for f in candidates:
        try:
            if f.stat().st_size <= 0:
                continue
            if _has_moov_box(f):
                return True
        except OSError:
            continue
    return False


def _move_session_to_discarded(sdir: Path, root: Path) -> Path | None:
    """Aparta una sesión temporal descartada a `Descartados` sin borrar sus segmentos."""
    dest_dir = root / "Descartados"
    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / sdir.name
        n = 2
        while dest.exists():
            dest = dest_dir / f"{sdir.name}-{n}"
            n += 1
        shutil.move(str(sdir), str(dest))
    except OSError as exc:
        print(i18n.tr("[!] No se pudo apartar el descartado {name}: {exc}",
                      name=sdir.name, exc=exc))
        return None
    return dest


async def recover_orphan_temp_sessions(
    config_mgr: ConfigManager,
    session_mgr: SessionManager,
    render_queue: asyncio.Queue,
    idle_seconds: float = 25.0,
) -> list[str]:
    config_mgr.reload()
    paths_cfg = config_mgr.data["paths"]
    temp_root = Path(paths_cfg["temp_dir"])

    # Además de la carpeta actual, revisar las anteriores: si se cambió temp_dir con
    # grabaciones abiertas y la app se cerró antes de que terminaran, sus trozos siguen ahí.
    roots: list[Path] = [temp_root]
    seen_roots = {os.path.normcase(str(temp_root))}
    prev = paths_cfg.get("previous_temp_dirs") or []
    if isinstance(prev, str):
        prev = [prev]
    for raw in prev:
        val = str(raw or "").strip()
        if not val:
            continue
        cand = Path(val)
        key = os.path.normcase(str(cand))
        if key in seen_roots:
            continue
        seen_roots.add(key)
        if cand.is_dir():
            roots.append(cand)
    roots = [r for r in roots if r.is_dir()]
    if not roots:
        return []

    output_dir = _resolve_output_dir(config_mgr, temp_root)
    active_keys = {k.lower() for k, t in session_mgr.active_sessions.items() if not t.done()}
    active_dirs = {
        str(Path(p).resolve()).lower()
        for p in getattr(session_mgr, "session_dirs", {}).values()
    }

    queued_names = set()
    for entry in list(getattr(render_queue, "_queue", [])):
        if isinstance(entry, (tuple, list)) and len(entry) >= 2:
            queued_names.add(Path(str(entry[1])).name)
        else:
            queued_names.add(Path(str(entry)).name)

    raw_progress = getattr(session_mgr, "render_progress", None)
    if isinstance(raw_progress, dict):
        queued_names.update(Path(str(k)).name for k in list(raw_progress.keys()))

    now = time.time()
    recovered = []

    for root in roots:
        for sdir in sorted(root.iterdir(), key=lambda p: p.name):
            if not sdir.is_dir() or sdir.name.startswith(("test_", ".")):
                continue
            if sdir.name in queued_names:
                continue

            resolved_key = str(sdir.resolve()).lower()
            if resolved_key in _ENQUEUED_ORPHAN_DIRS:
                continue

            if active_dirs:
                if resolved_key in active_dirs:
                    continue
            elif any(k.split("::", 1)[-1] in sdir.name.lower() for k in active_keys):
                # Compatibilidad con SessionManager mínimos (sin session_dirs)
                continue

            v_dir = sdir / "video"
            if not v_dir.exists():
                continue

            # Reservar antes del primer await: si dos vueltas (o el botón de la interfaz y la
            # comprobación periódica) coinciden, la segunda ve la marca y no encola otra vez.
            _ENQUEUED_ORPHAN_DIRS.add(resolved_key)
            queued = False
            try:
                try:
                    # Revisar miles de trozos tarda: en otro hilo para no frenar el motor
                    segs = await asyncio.to_thread(lambda d=v_dir: [f for f in _segment_files(d) if f.stat().st_size > 0])
                    if not segs:
                        # Sesión sin ningún segmento (falló al empezar): se elimina pasada 1 h
                        has_audio = bool(_segment_files(sdir / "audio"))
                        if not has_audio and now - sdir.stat().st_mtime > 3600 and not any(
                            f.is_file() and f.stat().st_size > 0 and f.suffix.lower() in _SEGMENT_SUFFIXES
                            for f in sdir.rglob("*")
                        ):
                            shutil.rmtree(sdir, ignore_errors=True)
                            print(i18n.tr("[i] Eliminada sesión temporal vacía: {name}", name=sdir.name))
                        continue
                    latest_mtime = await asyncio.to_thread(lambda: max(f.stat().st_mtime for f in segs))
                except OSError:
                    continue
                if now - latest_mtime < idle_seconds:
                    continue

                parts_manifest = (v_dir / "parts.json").exists()
                if _session_has_final_output(sdir, output_dir) and not parts_manifest:
                    # Ya tiene vídeo final: la carpeta temporal solo quedó de un cierre a medias.
                    # Con tramos a medias sí se reintenta: los ya renderizados se saltan solos
                    # (con un máximo de intentos dentro del render).
                    shutil.rmtree(sdir, ignore_errors=True)
                    (root / ".thumbs" / f"{sdir.name}.jpg").unlink(missing_ok=True)
                    print(i18n.tr("[i] Eliminada carpeta temporal ya renderizada: {name}",
                                  name=sdir.name))
                    continue

                if parts_manifest:
                    attempts = await asyncio.to_thread(read_parts_attempts, sdir)
                    max_attempts = MAX_PARTS_ATTEMPTS
                else:
                    if not await asyncio.to_thread(_video_session_joinable, v_dir, segs):
                        shutil.rmtree(sdir, ignore_errors=True)
                        (root / ".thumbs" / f"{sdir.name}.jpg").unlink(missing_ok=True)
                        print(i18n.tr("[i] Descartada sesión temporal sin inicio de vídeo unible: {name}",
                                      name=sdir.name))
                        continue
                    attempts = await asyncio.to_thread(read_render_attempts, sdir)
                    max_attempts = MAX_RENDER_ATTEMPTS
                if attempts >= max_attempts:
                    moved = await asyncio.to_thread(_move_session_to_discarded, sdir, root)
                    if moved is None:
                        continue
                    (root / ".thumbs" / f"{sdir.name}.jpg").unlink(missing_ok=True)
                    print(i18n.tr("[i] Descartada sesión temporal tras {n} intento(s) de render fallidos: {name}",
                                  n=attempts, name=sdir.name))
                    continue

                cleanup_partial_renders(sdir)
                await render_queue.put((sdir, sdir.name))
                queued = True
                recovered.append(sdir.name)
            finally:
                if not queued:
                    _ENQUEUED_ORPHAN_DIRS.discard(resolved_key)

    return recovered


def _locate_session_dir(temp_root: Path, session_name: str, explicit_dir: Path | None = None) -> Path | None:
    if explicit_dir and explicit_dir.exists():
        return explicit_dir
    if not temp_root.exists():
        return None
    clean_name = Path(session_name).name
    direct = temp_root / clean_name
    if direct.exists():
        return direct
    for sdir in temp_root.iterdir():
        if not sdir.is_dir():
            continue
        if sdir.name == clean_name or clean_name.lower() in sdir.name.lower() or sdir.name.lower() in clean_name.lower():
            return sdir
    return None


def _probe_single_media_duration(ffprobe_bin: str, media_file: Path) -> float | None:
    try:
        cmd = [
            ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(media_file),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        if res.returncode == 0 and res.stdout.strip():
            val = float(res.stdout.strip())
            if val > 0:
                return val
    except Exception:
        pass
    return None


_SESSION_DUR_CACHE: dict[str, float | None] = {}
_SESSION_DUR_PENDING: set[str] = set()
_SESSION_DUR_SEM: asyncio.Semaphore | None = None


async def _session_duration_cached(ffprobe_bin: str, session_dir: Path | None, budget: list[int] | None = None) -> float | None:
    """Duración de una sesión terminada. Se mide una sola vez y en segundo plano: mientras tanto
    devuelve None ("--:--") para que el estado responda al momento aunque haya muchas en cola."""
    global _SESSION_DUR_SEM
    if session_dir is None:
        return None
    key = str(session_dir)
    if key in _SESSION_DUR_CACHE:
        return _SESSION_DUR_CACHE[key]
    if key in _SESSION_DUR_PENDING:
        return None
    if _SESSION_DUR_SEM is None:
        _SESSION_DUR_SEM = asyncio.Semaphore(2)
    _SESSION_DUR_PENDING.add(key)

    async def measure():
        try:
            async with _SESSION_DUR_SEM:
                dur = await asyncio.to_thread(_estimate_session_duration_sync, ffprobe_bin, session_dir)
            if dur is not None:
                if len(_SESSION_DUR_CACHE) > 2000:
                    _SESSION_DUR_CACHE.clear()
                _SESSION_DUR_CACHE[key] = dur
        finally:
            _SESSION_DUR_PENDING.discard(key)

    asyncio.get_running_loop().create_task(measure())
    return None


def _estimate_session_duration_sync(ffprobe_bin: str, session_dir: Path | None) -> float | None:
    try:
        return _estimate_session_duration_unsafe(ffprobe_bin, session_dir)
    except OSError:
        return None  # la sesión se borró mientras se medía


def _probe_segment_with_init(ffprobe_bin: str, init_seg: Path, seg: Path,
                             key_file: Path | None = None) -> float | None:
    """Los fragmentos fMP4 no se pueden medir sueltos: se mide init+fragmento (duración - inicio)."""
    tmp = seg.parent.parent.parent / ".probe" / f"{seg.parent.parent.name}_{seg.stem}{seg.suffix}"
    try:
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(init_seg.read_bytes() + seg.read_bytes())
        k = key_file.read_text().strip() if key_file and key_file.exists() else ""
        decrypt = ["-decryption_key", k] if len(k) == 32 else []
        res = subprocess.run(
            [ffprobe_bin, "-v", "error", *decrypt, "-show_entries", "format=start_time,duration",
             "-of", "csv=p=0", str(tmp)],
            capture_output=True, text=True, timeout=10,
        )
        parts = [float(x) for x in res.stdout.strip().split(",") if x.strip() not in ("", "N/A")]
        if len(parts) == 2:
            start, dur = parts
            real = dur - start if start > 0 else dur
            return real if real > 0 else None
    except Exception:
        pass
    finally:
        tmp.unlink(missing_ok=True)
    return None


_OUTPUT_DIR_FOR_HISTORY: list[Path] = []


def _history_rel_path(path: str | None, *, check_exists: bool = True) -> str | None:
    if not path or not _OUTPUT_DIR_FOR_HISTORY:
        return None
    try:
        p = Path(path)
        base = Path(_OUTPUT_DIR_FOR_HISTORY[0])
        if check_exists:
            if not p.exists():
                return None
            p = p.resolve()
            base = base.resolve()
        return p.relative_to(base).as_posix()
    except (ValueError, OSError):
        return None


def _render_history_html(session_mgr: SessionManager) -> str:
    items = list(getattr(session_mgr, "render_history", []))
    if not items:
        return '<div class="muted">Todavía no ha terminado ningún render en esta sesión de la app.</div>'
    rows = []
    for h in items:
        vid = h.get("video_secs")
        ren = h.get("render_secs") or 0
        speed = f" (x{vid / ren:.1f})" if vid and ren > 0 else ""
        size = f"{h['size_mb']:.0f} MB" if h.get("size_mb") else "-"
        mark = '<span class="hist-ok">✓</span>' if h.get("ok") else '<span class="hist-bad">✗ error</span>'
        play = ""
        rel = _history_rel_path(h.get("path"))
        if rel:
            play = (f'<button type="button" class="icon-btn hist-play" data-play-p="{escape(rel)}" '
                    f'data-name="{escape(h["name"])}" title="Reproducir">&#9654;</button>')
        durations = i18n.tr("{vid} de vídeo en {ren}{speed}",
                            vid=_format_duration(vid), ren=_format_duration(ren), speed=speed)
        rows.append(
            f"<tr><td>{mark}{play}</td>"
            f'<td class="session-cell" title="{escape(h["name"])}">{escape(h["name"])}</td>'
            f'<td class="num-col">{escape(durations)}</td>'
            f'<td class="num-col">{escape(size)}</td>'
            f'<td class="num-col">{escape(str(h.get("codec", "")).upper())}</td>'
            f'<td class="num-col">{escape(h.get("finished", ""))}</td></tr>'
        )
    return (
        '<table class="hist-table"><thead><tr><th></th><th>Vídeo</th><th class="num-col">Duración / tiempo de render</th>'
        '<th class="num-col">Tamaño</th><th class="num-col">Códec</th><th class="num-col">Hora</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table>'
    )


def _estimate_session_duration_unsafe(ffprobe_bin: str, session_dir: Path | None) -> float | None:
    if session_dir is None or not session_dir.exists():
        return None

    v_dir = session_dir / "video"
    segs = sorted(
        [f for f in _segment_files(v_dir) if f.stat().st_size > 0],
        key=lambda p: p.name,
    ) if v_dir.exists() else []

    if not segs:
        mp4s = [f for f in session_dir.glob("*.mp4") if ".rendering.tmp." not in f.name and f.stat().st_size > 0]
        if mp4s:
            return _probe_single_media_duration(ffprobe_bin, mp4s[0])
        return None

    total_bytes = sum(f.stat().st_size for f in segs)
    cache_key = str(session_dir.resolve())
    cached = _DURATION_CACHE.get(cache_key)
    if cached and cached[0] == len(segs) and cached[1] is not None:
        return cached[1]

    sample_indices = sorted({0, len(segs) // 2, len(segs) - 1})
    sampled_durations = []
    sampled_bytes = 0

    inits = [f for f in _segment_files(v_dir, include_init=True) if _is_init_segment(f)]
    for idx in sample_indices:
        seg = segs[idx]
        if inits:
            # Con tramos (cambió el formato a mitad), cada muestra usa su inicio y su clave.
            init_seg, key_file = _init_and_key_for_segment(v_dir, seg)
            dur = (_probe_segment_with_init(ffprobe_bin, init_seg, seg, key_file)
                   if init_seg else None)
        else:
            dur = _probe_single_media_duration(ffprobe_bin, seg)
        if dur is not None:
            sampled_durations.append(dur)
            sampled_bytes += seg.stat().st_size

    estimated = None
    if sampled_durations:
        avg_dur = sum(sampled_durations) / len(sampled_durations)
        estimated = avg_dur * len(segs)
        if sampled_bytes > 0 and total_bytes > 0:
            byte_ratio = total_bytes / sampled_bytes
            if 0.5 <= byte_ratio <= 2.0:
                estimated = sum(sampled_durations) / sampled_bytes * total_bytes

    _DURATION_CACHE[cache_key] = (len(segs), estimated)
    return estimated


def _extract_frame_sync(ffmpeg_bin: str, v_dir: Path, out_jpg: Path) -> bool:
    if not v_dir.exists():
        return False
    segs, inits = _scan_segment_dir_fast(v_dir, keep=120)
    if not segs:
        return False

    latest_seg = segs[-1]
    init_seg, key_file = _init_and_key_for_segment(v_dir, latest_seg, inits=inits)
    # Emisiones cifradas (SAMPLE-AES/ClearKey): la clave hex va junto a los fragmentos
    k = key_file.read_text().strip() if key_file and key_file.exists() else ""
    decrypt = ["-decryption_key", k] if len(k) == 32 else []

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    # Nombres únicos por llamada: dos extracciones a la vez de la misma sesión (la app pide el
    # estado varias veces en paralelo) compartían el temporal y una borraba el de la otra
    # mientras ffmpeg lo tenía abierto ([WinError 32]).
    token = uuid.uuid4().hex[:8]
    tmp_jpg = out_jpg.with_suffix(f".{token}.tmp.jpg")

    def grab(source: Path) -> bool:
        cmd = [
            ffmpeg_bin, "-y", "-loglevel", "error", *decrypt,
            "-i", str(source),
            "-vf", "scale=320:-1", "-q:v", "5", "-update", "1", str(tmp_jpg),
        ]
        res = subprocess.run(cmd, capture_output=True, timeout=6)
        return res.returncode == 0 and tmp_jpg.exists() and tmp_jpg.stat().st_size > 0

    merged_ts: Path | None = None
    try:
        if init_seg is not None and init_seg.exists() and init_seg.stat().st_size > 0:
            # fMP4 (Chaturbate, Stripchat...): init + último fragmento basta para decodificar,
            # y con `-update 1` ffmpeg deja en el JPG el ÚLTIMO fotograma (el más cercano al
            # directo). Antes se unían 40-120 segmentos y se tomaba el primero: la miniatura
            # llegaba a tener ~1 minuto de retraso y escribir decenas de MB por sesión.
            # Solo si el último fragmento aún está a medio escribir se amplía la ventana.
            merged_ts = out_jpg.with_suffix(f".{token}.tmp" + latest_seg.suffix.lower())
            windows = [segs[-1:], segs[-2:]]
            if len(segs) >= 2:
                windows.append(segs[-2:-1])
            windows.extend([segs[-5:], segs[-20:]])
            for window in windows:
                if not window:
                    continue
                with merged_ts.open("wb") as dst:
                    dst.write(init_seg.read_bytes())
                    for seg in window:
                        dst.write(seg.read_bytes())
                if grab(merged_ts):
                    tmp_jpg.replace(out_jpg)
                    return True
        else:
            # El último trozo puede estar a medio escribir: se prueban los más recientes
            for seg in reversed(segs[-5:]):
                if grab(seg):
                    tmp_jpg.replace(out_jpg)
                    return True
    except Exception:
        pass
    finally:
        for tmp in (tmp_jpg, merged_ts):
            if tmp is None:
                continue
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass  # otro proceso todavía lo tiene abierto; se queda como temporal

    return False


async def _ensure_session_thumb(
    temp_root: Path,
    session_name: str,
    ffmpeg_bin: str,
    min_age_sec: float = 8.0,
    session_dir: Path | None = None,
) -> Path | None:
    safe_name = Path(session_name).name
    if safe_name != session_name or safe_name.startswith("test_"):
        return None
    # La sesión puede estar en otra carpeta temporal (p. ej. si se cambió temp_dir con
    # grabaciones en curso): se extrae de su carpeta real y la miniatura se guarda en la actual.
    sdir = session_dir if session_dir is not None else temp_root / safe_name
    v_dir = sdir / "video"
    thumb_path = temp_root / ".thumbs" / f"{safe_name}.jpg"

    def _thumb_fresh() -> bool:
        try:
            return thumb_path.exists() and time.time() - thumb_path.stat().st_mtime < min_age_sec
        except OSError:
            return False

    if await asyncio.to_thread(_thumb_fresh):
        return thumb_path

    ok = await asyncio.to_thread(_extract_frame_sync, ffmpeg_bin, v_dir, thumb_path)
    if ok and await asyncio.to_thread(thumb_path.exists):
        return thumb_path
    if await asyncio.to_thread(thumb_path.exists):
        return thumb_path
    return None


def session_thumb_path(temp_root: Path, session_name: str) -> Path | None:
    """Miniatura ya guardada de una sesión (o None). No ejecuta nada."""
    safe_name = Path(session_name).name
    if safe_name != session_name or safe_name.startswith("test_"):
        return None
    thumb = temp_root / ".thumbs" / f"{safe_name}.jpg"
    try:
        return thumb if thumb.exists() and thumb.stat().st_size > 0 else None
    except OSError:
        return None


def order_thumb_candidates(rows: list[dict], mtimes: dict[str, float]) -> list[dict]:
    """Ordena las sesiones para que las que no tienen miniatura o la tienen más vieja vayan primero."""
    return sorted(rows, key=lambda r: (float(mtimes.get(r["name"], 0.0)), r["name"]))


# Miniaturas en segundo plano: como mucho _THUMB_CONCURRENCY a la vez, un intento por sesión
# cada _THUMB_RETRY_SECONDS, y nunca dos para la misma sesión.
_THUMB_CONCURRENCY = 2
_THUMB_RETRY_SECONDS = 30.0
_THUMB_ATTEMPTS: dict[str, float] = {}
_THUMB_TASKS: dict[str, asyncio.Task] = {}


def schedule_session_thumb(temp_root: Path, session_name: str, ffmpeg_bin: str,
                           min_age_sec: float = 20.0, session_dir: Path | None = None) -> None:
    """Lanza (sin esperar) la miniatura de una sesión si toca. Pensado para el estado de la API."""
    safe_name = Path(session_name).name
    if safe_name != session_name or safe_name.startswith("test_"):
        return
    thumb = temp_root / ".thumbs" / f"{safe_name}.jpg"
    now = time.time()
    if now - _THUMB_ATTEMPTS.get(safe_name, 0.0) < _THUMB_RETRY_SECONDS:
        return
    task = _THUMB_TASKS.get(safe_name)
    if task is not None and not task.done():
        return
    if sum(1 for t in _THUMB_TASKS.values() if not t.done()) >= _THUMB_CONCURRENCY:
        return  # las demás esperan a la siguiente consulta del estado

    async def run() -> None:
        def _fresh() -> bool:
            try:
                return thumb.exists() and time.time() - thumb.stat().st_mtime < min_age_sec
            except OSError:
                return False

        if await asyncio.to_thread(_fresh):
            _THUMB_ATTEMPTS[safe_name] = time.time()
            return
        _THUMB_ATTEMPTS[safe_name] = time.time()
        await _ensure_session_thumb(temp_root, session_name, ffmpeg_bin, min_age_sec=0,
                                    session_dir=session_dir)

    _THUMB_TASKS[safe_name] = asyncio.create_task(run())


_RESOLUTION_CACHE: dict[str, tuple[float, str | None]] = {}
_RESOLUTION_TTL = 60.0


def _probe_video_resolution(ffprobe_bin: str, media_file: Path) -> str | None:
    """Resolución real de un vídeo o segmento fMP4 con ffprobe: 1080p, 720p, 480p..."""
    try:
        res = subprocess.run(
            [ffprobe_bin, "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height", "-of", "json", str(media_file)],
            capture_output=True, text=True, timeout=8,
        )
        if res.returncode != 0:
            return None
        data = json.loads(res.stdout or "{}")
        stream = (data.get("streams") or [{}])[0]
        w, h = stream.get("width"), stream.get("height")
        if w is None or h is None:
            return None
        w, h = int(w), int(h)
        if w > 0 and h > 0:
            # Altura + p, igual que la etiqueta de calidad de las plataformas:
            # 1920x1080 -> 1080p y un vertical 720x960 de Stripchat -> 960p.
            return f"{h}p"
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        pass
    return None


_INIT_RESOLUTION_MAX_BYTES = 8 * 1024 * 1024


def _resolution_from_init(media_file: Path) -> str | None:
    """Resolución de un init fMP4 leyendo tkhd/SPS en Python (sin lanzar ffprobe)."""
    try:
        if media_file.stat().st_size > _INIT_RESOLUTION_MAX_BYTES:
            return None
        res = init_resolution(media_file.read_bytes())
        if res and res[1] > 0:
            return f"{res[1]}p"
    except (OSError, ValueError, TypeError, IndexError, KeyError, struct.error):
        pass
    return None


def _session_resolution(ffprobe_bin: str | None, session_dir: Path) -> str | None:
    """Resolución actual de una grabación: la del init del último segmento (fMP4) o del TS."""
    if not ffprobe_bin:
        return None
    cache_key = str(session_dir)
    now = time.time()
    cached = _RESOLUTION_CACHE.get(cache_key)
    if cached and now - cached[0] < _RESOLUTION_TTL:
        return cached[1]
    v_dir = session_dir / "video"
    target: Path | None = None
    try:
        segs, inits = _scan_segment_dir_fast(v_dir, keep=4)
        if segs:
            latest = segs[-1]
            init_seg, _key = _init_and_key_for_segment(v_dir, latest, inits=inits)
            target = init_seg if init_seg is not None and init_seg.exists() else latest
        elif inits:
            target = inits[-1]
    except (OSError, ValueError, TypeError):
        return None
    if target is None:
        # Grabación recién abierta: aún no hay ni init ni segmentos. No se cachea el None,
        # o el panel se queda sin resolución hasta que caduque el TTL aunque el primer
        # segmento llegue un segundo después.
        return None
    try:
        if _is_init_segment(target):
            # El init fMP4 ya trae la resolución (tkhd/SPS). Evita el ffprobe de 8 s que
            # bloqueaba la construcción del estado y, si agotaba el tiempo, repetía el error.
            result = _resolution_from_init(target)
            if result is None:
                result = _probe_video_resolution(ffprobe_bin, target)
        else:
            result = _probe_video_resolution(ffprobe_bin, target)
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        result = None
    if len(_RESOLUTION_CACHE) > 2000:
        _RESOLUTION_CACHE.clear()
    _RESOLUTION_CACHE[cache_key] = (now, result)
    return result


def _collect_active_sessions(temp_root: Path, session_mgr: SessionManager,
                             ffprobe_bin: str | None = None) -> list[dict]:
    active_keys = {k for k, t in session_mgr.active_sessions.items() if not t.done()}
    rows = []
    if not active_keys:
        return rows
    # Las carpetas reales de las grabaciones en curso. No se recorre solo temp_root: si se
    # cambió la carpeta temporal con sesiones abiertas, esas siguen escribiendo en la antigua
    # y antes desaparecían del panel aunque seguían grabando.
    session_dirs = [Path(p) for p in getattr(session_mgr, "session_dirs", {}).values()]
    dirs = session_dirs
    if not dirs and temp_root.exists():
        dirs = [d for d in temp_root.iterdir() if d.is_dir()]
    current = {d.name for d in session_dirs}
    for sdir in sorted(dirs, key=lambda p: p.name):
        if not sdir.is_dir() or sdir.name.startswith("test_") or sdir.name.startswith("."):
            continue
        if current:
            is_act = sdir.name in current
        else:
            is_act = any(k.split("::", 1)[-1] in sdir.name.lower() for k in active_keys)
        if not is_act:
            continue
        v_segs, v_bytes, v_new = segment_stats(sdir / "video")
        a_segs, a_bytes, a_new = segment_stats(sdir / "audio")
        mb = (v_bytes + a_bytes) / (1024 * 1024)
        newest = max(v_new, a_new)
        if not newest:
            try:
                newest = sdir.stat().st_mtime
            except OSError:
                continue  # la carpeta se acaba de renderizar y borrar
        rows.append({
            "name": sdir.name,
            "dir": str(sdir),
            "media": _segment_summary(v_segs, a_segs),
            "mb": f"{mb:.1f}",
            "resolution": _session_resolution(ffprobe_bin, sdir),
            "has_video": v_segs > 0,
            "age": time.time() - newest,
        })
    return rows


def _find_latest_session_for_model(active_rows_data: list[dict], platform: str, username: str) -> str | None:
    p_low = platform.strip().lower()
    u_low = username.strip().lower()
    matches = [
        r["name"]
        for r in active_rows_data
        if u_low in r["name"].lower() and (not p_low or p_low in r["name"].lower())
    ]
    if not matches:
        matches = [r["name"] for r in active_rows_data if u_low in r["name"].lower()]
    return matches[-1] if matches else None


async def _extract_nvenc_progress(
    session_mgr: SessionManager,
    render_queue: asyncio.Queue,
    temp_root: Path,
    ffprobe_bin: str,
    post: Any | None = None,
) -> tuple[int, list[dict[str, Any]]]:
    items = []
    seen_names = set()
    now = time.time()
    budget = [3]

    queued_map = {}
    queue_items = list(getattr(render_queue, "_queue", []))
    for entry in queue_items:
        if isinstance(entry, (tuple, list)) and len(entry) >= 2:
            s_dir = Path(entry[0]) if entry[0] else None
            name = str(entry[1])
        else:
            s_dir = None
            name = str(entry)
        queued_map[name] = s_dir

    raw_progress = getattr(session_mgr, "render_progress", None)
    if isinstance(raw_progress, dict):
        for name, info in list(raw_progress.items()):
            s_name = str(name)
            pct = None
            label = i18n.tr("Trabajando")
            elapsed_str = i18n.tr("Trabajando: --:--")
            s_dir = queued_map.get(s_name)
            is_working = True

            if isinstance(info, (int, float)):
                pct = max(0.0, min(100.0, float(info)))
                label = i18n.tr(f"Trabajando • {pct:.0f}%")
            elif isinstance(info, dict):
                if info.get("session_dir"):
                    s_dir = Path(info["session_dir"])
                if info.get("progress") is not None:
                    pct = max(0.0, min(100.0, float(info["progress"])))
                if info.get("queued"):
                    is_working = False
                    label = i18n.tr("En cola")
                else:
                    label = i18n.tr(str(info.get("status") or "Trabajando")) + (
                        f" • {pct:.0f}%" if pct is not None else ""
                    )
                started = info.get("started_at") or info.get("start_time")
                if isinstance(started, (int, float)) and started > 0:
                    elapsed_str = i18n.tr("Trabajando: {elapsed}", elapsed=_format_duration(now - float(started)))
                elif info.get("elapsed"):
                    elapsed_str = i18n.tr("Trabajando: {elapsed}", elapsed=info["elapsed"])

            if is_working and "Trabajando:" not in elapsed_str:
                since = _NVENC_WORKING_SINCE.setdefault(s_name, now)
                elapsed_str = i18n.tr("Trabajando: {elapsed}", elapsed=_format_duration(now - since))

            done = info.get("done") if isinstance(info, dict) else None
            total = info.get("total") if isinstance(info, dict) else None
            speed = info.get("speed") if isinstance(info, dict) else None
            stage = info.get("stage") if isinstance(info, dict) else None
            if is_working and isinstance(done, (int, float)):
                # Progreso real de ffmpeg: "03:00 renderizado de 10:00"
                if isinstance(total, (int, float)) and total > 0:
                    pct = max(0.0, min(100.0, done / total * 100))
                    duration_str = i18n.tr("{done} renderizado de {total}", done=_format_duration(done), total=_format_duration(total))
                    if speed and speed > 0 and done < total:
                        elapsed_str += i18n.tr(" · quedan ~{left}", left=_format_duration((total - done) / speed))
                else:
                    duration_str = i18n.tr("{done} renderizado", done=_format_duration(done))
                stage_text = i18n.tr(stage) if stage else i18n.tr("Renderizando")
                label = f"{stage_text} • {pct:.0f}%" if pct is not None else stage_text
                if speed:
                    label += f" • x{speed:.1f}"
            elif is_working and stage:
                label = i18n.tr(str(stage))
                duration_str = i18n.tr("Preparando…")
            else:
                resolved_dir = _locate_session_dir(temp_root, s_name, s_dir)
                video_dur = await _session_duration_cached(ffprobe_bin, resolved_dir, budget)
                duration_str = i18n.tr("Vídeo final: {dur}", dur=_format_duration(video_dur))
            items.append({
                "name": s_name,
                "pct": pct,
                "label": label,
                "elapsed_str": elapsed_str,
                "duration_str": duration_str,
                "is_working": is_working,
            })
            seen_names.add(s_name)

    for name, s_dir in queued_map.items():
        if name in seen_names:
            continue
        seen_names.add(name)
        resolved_dir = _locate_session_dir(temp_root, name, s_dir)
        video_dur = await _session_duration_cached(ffprobe_bin, resolved_dir, budget)
        items.append({
            "name": name,
            "pct": None,
            "label": i18n.tr("En cola"),
            "elapsed_str": i18n.tr("En espera de turno"),
            "duration_str": i18n.tr("Vídeo final: {dur}", dur=_format_duration(video_dur)),
            "is_working": False,
        })

    # Uniones/cierres del posproceso en segundo plano: también son trabajo de render
    # aunque NVENC ya haya terminado la sesión. Se muestran en la misma lista.
    if post is not None:
        try:
            merge_jobs = post.active_jobs()
        except Exception:
            merge_jobs = []
        for job in merge_jobs:
            name = str(job.get("name") or "")
            if not name or name in seen_names:
                continue
            seen_names.add(name)
            pieces = max(1, int(job.get("pieces") or 1))
            stage = str(job.get("stage") or "merging")
            total_str = _format_duration(float(job.get("total_seconds") or 0.0))
            verb = i18n.tr("Uniendo") if pieces > 1 else i18n.tr("Finalizando")
            if stage == "queued":
                label = i18n.tr("En cola para unir {pieces} trozos", pieces=pieces) if pieces > 1 else i18n.tr("En cola para finalizar")
                items.append({
                    "name": name,
                    "pct": None,
                    "label": label,
                    "elapsed_str": i18n.tr("En espera de turno"),
                    "duration_str": i18n.tr("Vídeo final: {dur}", dur=total_str),
                    "is_working": False,
                })
            else:
                if stage == "probing":
                    label = i18n.tr("Comprobando unión...")
                elif stage == "finishing":
                    label = i18n.tr("Cerrando vídeo...")
                else:
                    label = i18n.tr("Uniendo {pieces} trozos...", pieces=pieces) if pieces > 1 else i18n.tr("Uniendo vídeo...")
                duration_str = (i18n.tr("{pieces} trozos · {total}", pieces=pieces, total=total_str) if pieces > 1
                                else i18n.tr("Vídeo final: {dur}", dur=total_str))
                items.append({
                    "name": name,
                    "pct": None,
                    "label": label,
                    "elapsed_str": i18n.tr("{verb}: {elapsed}", verb=verb, elapsed=_format_duration(float(job.get("elapsed") or 0.0))),
                    "duration_str": duration_str,
                    "is_working": True,
                })

    active_nvenc_names = {it["name"] for it in items if it["is_working"]}
    for stale in list(_NVENC_WORKING_SINCE.keys()):
        if stale not in active_nvenc_names:
            _NVENC_WORKING_SINCE.pop(stale, None)

    missing = max(0, render_queue.qsize() - len([it for it in items if not it["is_working"]]))
    for idx in range(missing):
        items.append({
            "name": i18n.tr("Sesión en cola #{n}", n=idx + 1),
            "pct": None,
            "label": i18n.tr("En cola"),
            "elapsed_str": i18n.tr("En espera de turno"),
            "duration_str": i18n.tr("Vídeo final: {dur}", dur="--:--"),
            "is_working": False,
        })

    total_nvenc = max(render_queue.qsize(), len(items))
    return total_nvenc, items


def _find_existing_entry(platform: str, username: str) -> str | None:
    return "models.db" if models_store.get_store().has(platform, username) else None


_ICON_BELL = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/></svg>'
_ICON_PAUSE = '<svg viewBox="0 0 24 24" width="15" height="15" fill="currentColor"><rect x="6" y="5" width="4" height="14" rx="1"/><rect x="14" y="5" width="4" height="14" rx="1"/></svg>'
_ICON_PLAY = '<svg viewBox="0 0 24 24" width="15" height="15" fill="currentColor"><path d="M7 5v14l12-7z"/></svg>'
_ICON_TRASH = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/></svg>'


def _format_age(sec: float) -> str:
    sec = max(0, int(sec))
    return f"{sec}s" if sec < 120 else f"{sec // 60}m"


def _age_class(sec: float) -> str:
    return "age-bad" if sec > 45 else ("age-warn" if sec > 20 else "age-ok")


def _log_lines_html() -> str:
    rows = []
    for stamp, level, text in reversed(log_buffer.recent()):
        rows.append(f'<div class="log-line lv-{level}"><span class="log-t">{stamp}</span>{escape(text)}</div>')
    return "".join(rows) or f'<div class="muted">{escape(i18n.tr("No hay mensajes todavía."))}</div>'


def _model_state(session_mgr: SessionManager, key: str, active_sessions: list[str]) -> str:
    if key in active_sessions:
        return "Grabando"
    watching = bool(getattr(session_mgr, "recording_enabled", True))
    if watching:
        pause_fn = getattr(session_mgr, "is_watch_paused", None)
        if callable(pause_fn):
            watching = not pause_fn()
    if not watching:
        if not models_store.get_store().is_enabled(key):
            return "Pausado"
        if not session_mgr.state.in_focus(key):
            return "Fuera del modo solo"
        return "En pausa"
    if key in getattr(session_mgr, "unrecordable", {}):
        return "No grabable"
    if not models_store.get_store().is_enabled(key):
        return "Pausado"
    if not session_mgr.state.in_focus(key):
        return "Fuera del modo solo"
    if key in getattr(session_mgr, "waiting_limit", ()):
        return "En espera (límite)"
    return "Vigilando"


def _remove_model_everywhere(platform: str, username: str) -> list[str]:
    """Quita el modelo de models.db. Devuelve de dónde se quitó."""
    return ["models.db"] if models_store.get_store().remove(platform, username) else []


def _disk_pills_html(config_mgr: ConfigManager) -> str:
    min_free = float(config_mgr.data["settings"].get("min_free_gb", 20))
    seen = set()
    parts = []
    for label, key in (("Grabaciones", "output_dir"), ("Temporales", "temp_dir")):
        path = config_mgr.data["paths"].get(key)
        if not path:
            continue
        drive = system_utils.drive_label(path)
        if drive in seen:
            continue
        seen.add(drive)
        gb = system_utils.free_gb(path)
        if gb is None:
            continue
        txt = f"{gb / 1024:.2f} TB" if gb >= 1024 else f"{gb:.0f} GB"
        cls = "disk-pill low" if min_free > 0 and gb < min_free else ("disk-pill warn" if gb < min_free * 2 else "disk-pill")
        title = f"{i18n.tr(label)}: {path}"
        free = i18n.tr("{drive} {size} libres", drive=drive, size=txt)
        parts.append(f'<span class="{cls}" title="{escape(title)}">{escape(free)}</span>')
    return "".join(parts)


def _settings_form_html(config_mgr: ConfigManager) -> str:
    st = config_mgr.data["settings"]
    paths = config_mgr.data["paths"]
    on_launch = str(st.get("recording_on_launch", "off")).lower()

    def chk(name: str, default: bool) -> str:
        return " checked" if st.get(name, default) else ""

    def opt(value: str, label: str) -> str:
        return f'<option value="{value}"{" selected" if on_launch == value else ""}>{label}</option>'

    codec_now = str(st.get("video_codec", "h264")).lower()

    def codec_opt(value: str, label: str) -> str:
        return f'<option value="{value}"{" selected" if codec_now == value else ""}>{label}</option>'

    quality_now = str(st.get("recording_quality", "best")).lower()

    def quality_opt(value: str, label: str) -> str:
        return f'<option value="{value}"{" selected" if quality_now == value else ""}>{label}</option>'

    autostart_ok = system_utils.autostart_supported()
    autostart_on = system_utils.is_autostart_enabled()
    autostart_note = (
        "Se abre minimizada en la bandeja." if autostart_ok
        else "Solo disponible al usar StreamRecorderStudio.exe."
    )
    return f"""
      <form method="post" action="/settings" class="settings-grid" id="settingsForm">
        <div class="card">
          <h2>Postproceso de vídeos</h2>
          <label class="field">
            <span>Unir cortes del mismo modelo si están separados menos de</span>
            <span class="inline"><input type="number" name="merge_gap_minutes" min="0" max="240" step="1" value="{float(st.get('merge_gap_minutes', 10)):g}" /> minutos</span>
            <small>Une sin recodificar los vídeos de un mismo directo que se cortó (reconexiones, reinicios de la app). 0 = no unir.</small>
          </label>
          <label class="field">
            <span>Descartar vídeos finales de menos de</span>
            <span class="inline"><input type="number" name="min_recording_seconds" min="0" max="3600" step="5" value="{float(st.get('min_recording_seconds', 0)):g}" /> segundos</span>
            <small>Se comprueba después de unir los cortes. 0 = no descartar nunca.</small>
          </label>
        </div>

        <div class="card">
          <h2>Grabación y disco</h2>
          <label class="field">
            <span>Al abrir la app, la vigilancia</span>
            <select name="recording_on_launch">
              {opt("off", "Empieza detenida")}
              {opt("on", "Empieza activa")}
              {opt("last", "Como estaba al cerrar")}
            </select>
          </label>
          <label class="field">
            <span>Reiniciar una grabación si no llegan segmentos en</span>
            <span class="inline"><input type="number" name="stall_seconds" min="0" max="3600" step="5" value="{float(st.get('stall_seconds', 90)):g}" /> segundos</span>
            <small>Vigilante de atascos: corta la grabación, conserva lo grabado y la reabre al momento si sigue en directo. 0 = desactivado.</small>
          </label>
          <label class="field">
            <span>Pausar la grabación si quedan menos de</span>
            <span class="inline"><input type="number" name="min_free_gb" min="0" max="10000" step="1" value="{float(st.get('min_free_gb', 20)):g}" /> GB libres</span>
            <small>Se comprueba en la unidad de grabaciones y en la de temporales. 0 = no comprobar.</small>
          </label>
          <label class="check"><input type="checkbox" name="low_priority"{chk("low_priority", True)} /> Prioridad baja del motor (no quitar fps a juegos)</label>
          <small class="muted">El motor y sus ffmpeg corren por debajo de lo normal: grabando o uniendo no compiten con el juego. Se aplica al reiniciar el motor.</small>
          <label class="check"><input type="checkbox" name="record_schedule_enabled"{chk("record_schedule_enabled", False)} /> Grabar solo dentro de un horario</label>
          <label class="field">
            <span>Horario de grabación (de–a)</span>
            <span class="inline">
              <input type="time" name="record_schedule_from" value="{escape(str(st.get('record_schedule_from', '00:00')))}" />
              <input type="time" name="record_schedule_to" value="{escape(str(st.get('record_schedule_to', '08:00')))}" />
            </span>
            <small>Puede cruzar la medianoche (23:00–08:00). Fuera del horario no se empiezan grabaciones nuevas; las que ya están en marcha siguen hasta que la emisión termina.</small>
          </label>
          <label class="field">
            <span>Acción al terminar cada vídeo</span>
            <input type="text" name="post_action_command" placeholder="ej.: mover el vídeo a otra carpeta o subirlo" value="{escape(str(st.get('post_action_command', '')))}" />
            <small>Comando propio que se ejecuta cuando un vídeo final está listo (vacío = nada). Marcadores: {{path}}, {{dir}}, {{name}}, {{model}}, {{platform}}. Su salida se guarda en <code>temporales\\logs\\post_action.log</code>.</small>
          </label>
        </div>

        <div class="card">
          <h2>Avisos y ventana</h2>
          <label class="check"><input type="checkbox" name="notify_on_live"{chk("notify_on_live", True)} /> Avisar cuando un modelo con campana se conecta</label>
          <label class="check"><input type="checkbox" name="focus_new_models"{chk("focus_new_models", False)} /> Incluir en el modo solo las modelos nuevas</label>
          <label class="check"><input type="checkbox" name="notify_on_render"{chk("notify_on_render", False)} /> Avisar cuando un vídeo final está listo</label>
          <label class="check"><input type="checkbox" name="close_to_tray"{chk("close_to_tray", True)} /> La X de la ventana minimiza a la bandeja (salir desde el icono de la bandeja)</label>
          <label class="check{"" if autostart_ok else " disabled"}"><input type="checkbox" name="start_with_windows"{" checked" if autostart_on else ""}{"" if autostart_ok else " disabled"} /> Abrir con Windows</label>
          <small class="muted">{autostart_note}</small>
          <div style="margin-top:12px;"><button type="submit" class="secondary" formaction="/notify/test" formnovalidate>Probar aviso</button></div>
        </div>

        <div class="card">
          <h2>Rutas y comprobación</h2>
          <label class="field"><span>Carpeta de grabaciones (vídeos finales)</span>
            <input type="text" name="output_dir" value="{escape(str(paths.get('output_dir', '')))}" /></label>
          <label class="field"><span>Carpeta de temporales (segmentos mientras graba)</span>
            <input type="text" name="temp_dir" value="{escape(str(paths.get('temp_dir', '')))}" /></label>
          <label class="field"><span>Ruta de ffmpeg.exe</span>
            <input type="text" name="ffmpeg_path" value="{escape(str(paths.get('ffmpeg_path', '')))}" /></label>
          <label class="field">
            <span>Comprobar los canales cada</span>
            <span class="inline"><input type="number" name="check_interval_seconds" min="10" max="600" step="5" value="{float(st.get('check_interval_seconds', 30)):g}" /> segundos</span>
            <small>Las rutas nuevas se aplican a las siguientes grabaciones y renders; lo que ya está en marcha sigue donde estaba.</small>
          </label>
          <label class="field">
            <span>Actualizar espectadores cada</span>
            <span class="inline"><input type="number" name="viewers_refresh_seconds" min="0" max="3600" step="5" value="{float(st.get('viewers_refresh_seconds', 30)):g}" /> segundos</span>
            <small>0 = en cada comprobación. Durante una grabación los espectadores se refrescan con este intervalo.</small>
          </label>
          <label class="field">
            <span>Calidad de grabación</span>
            <select name="recording_quality">
              {quality_opt("best", "La mejor resolución disponible")}
              {quality_opt("bitrate", "El mayor bitrate anunciado")}
              {quality_opt("1080p", "Como máximo 1080p")}
              {quality_opt("720p", "Como máximo 720p")}
              {quality_opt("480p", "Como máximo 480p")}
            </select>
            <small>Si la variante elegida no da segmentos, se prueba la siguiente y se avisa en el log.</small>
          </label>
        </div>

        <div class="card">
          <h2>Vídeo final</h2>
          <label class="field">
            <span>Códec (GPU)</span>
            <select name="video_codec">
              {codec_opt("h264", "H.264 — máxima compatibilidad")}
              {codec_opt("hevc", "H.265 / HEVC — ~30-50% menos espacio")}
              {codec_opt("av1", "AV1 — el que menos ocupa, menos compatible")}
            </select>
            <small>Se aplica a los siguientes renders. Los trozos con códec distinto no se unen entre sí.</small>
          </label>
          <label class="field">
            <span>Decodificación al recodificar</span>
            <select name="hwaccel">
              <option value="auto"{" selected" if str(st.get('hwaccel', 'auto')).lower() != 'off' else ""}>GPU (automático)</option>
              <option value="off"{" selected" if str(st.get('hwaccel', 'auto')).lower() == 'off' else ""}>Procesador (CPU)</option>
            </select>
            <small>Recodificar (cola de render y «comprimir» de la biblioteca) decodifica en la GPU y deja el procesador libre: un minuto de vídeo pasa de ~63 s de CPU a ~0,4 s. Unir sin recodificar no usa ni una cosa ni la otra.</small>
          </label>
          <label class="field">
            <span>Marca de agua en el vídeo final</span>
            <input type="text" name="watermark_text" maxlength="64" placeholder="StreamRecorder" value="{escape(str(st.get('watermark_text', '')))}" />
            <small>Texto discreto en la esquina inferior derecha. Vacío = sin marca. Al ponerla, el vídeo se recodifica al unirlo (tarda más que la unión instantánea).</small>
          </label>
          <label class="field">
            <span>Nombre del vídeo final</span>
            <input type="text" id="filenameTemplate" name="filename_template" maxlength="200" value="{escape(str(st.get('filename_template', '')))}" placeholder="{escape(filenames.DEFAULT_FILENAME_TEMPLATE)}" />
            <small>Marcadores: <code>{{model_username}}</code>, <code>{{Platform}}</code> (MAYÚSCULAS), <code>{{platform}}</code> (tal cual), <code>{{DateTime}}</code>, <code>{{Date}}</code> y <code>{{Time}}</code>. Todo lo demás se escribe tal cual (_, [, ], -, espacios...); solo se sustituyen los caracteres que Windows no admite en un nombre de archivo. <code>.mp4</code> se añade solo. Vacío = nombre clásico.</small>
            <div class="inline"><code>{{Platform}}_[{{model_username}}]_[{{DateTime}}]</code></div>
            <div id="filenamePreview" class="clean-preview"></div>
          </label>
          <label class="check"><input type="checkbox" name="folder_per_model"{chk("folder_per_model", True)} /> Guardar cada modelo en su propia carpeta</label>
          <small class="muted">Los vídeos que ya tienes no se mueven.</small>
          <label class="check"><input type="checkbox" name="download_posts"{chk("download_posts", False)} /> Descargar automáticamente los posts públicos de las modelos</label>
          <small class="muted">Guarda fotos y vídeos en Grabaciones/modelo/Posts y la foto de perfil en Profile-Picture. Ignora modelos pausadas o fuera del modo solo.</small>
          <label class="check"><input type="checkbox" name="posts_redownload_missing"{chk("posts_redownload_missing", False)} /> Volver a descargar posts borrados</label>
        </div>

        <div class="card">
          <h2>Limpieza automática</h2>
          <p class="warn-note">Borra vídeos finales de la carpeta de grabaciones (los de la app: nombre clásico o personalizado, también los antiguos). Se revisa cada 10 min. Desactivada con 0.</p>
          <label class="field">
            <span>Borrar vídeos de más de</span>
            <span class="inline"><input type="number" id="cleanDays" name="cleanup_max_age_days" min="0" max="3650" step="1" value="{float(st.get('cleanup_max_age_days', 0)):g}" /> días</span>
          </label>
          <label class="field">
            <span>Máximo por modelo</span>
            <span class="inline"><input type="number" id="cleanGb" name="cleanup_max_gb_per_model" min="0" max="100000" step="1" value="{float(st.get('cleanup_max_gb_per_model', 0)):g}" /> GB (borra los más antiguos)</span>
          </label>
          <div id="cleanPreview" class="clean-preview">Limpieza desactivada.</div>
        </div>

        <div class="card">
          <h2>Red y avisos</h2>
          <label class="field">
            <span>Proxy para las conexiones salientes</span>
            <input type="text" name="proxy_url" placeholder="http://usuario:clave@proxy:8080" value="{escape(str(st.get('proxy_url', '')))}" />
            <small>Vacío = conexión directa. Proxy HTTP o HTTPS para las plataformas, la búsqueda de perfiles y las descargas. Se aplica al reiniciar el motor.</small>
          </label>
          <label class="field">
            <span>Servidores DNS para las descargas</span>
            <input type="text" name="dns_servers" placeholder="1.1.1.1, 9.9.9.9" value="{escape(str(st.get('dns_servers', '')))}" />
            <small>Vacío = los del sistema. Si el DNS de tu red tarda o falla (errores «HTTP 0» en Chaturbate), pon aquí servidores que respondan, separados por comas. Se aplica al reiniciar el motor.</small>
          </label>
          <label class="field">
            <span>Webhook de los avisos</span>
            <input type="text" name="webhook_url" placeholder="https://discord.com/api/webhooks/..." value="{escape(str(st.get('webhook_url', '')))}" />
            <small>Vacío = desactivado. Recibe los mismos avisos que la app (en directo, vídeo listo, poco espacio...). Sirve cualquier URL que acepte JSON: Discord, ntfy, Telegram...</small>
          </label>
          <label class="field">
            <span>Cuerpo JSON del webhook</span>
            <textarea name="webhook_template" rows="3">{escape(str(st.get('webhook_template', '')))}</textarea>
            <small>Marcadores: {{title}}, {{message}}, {{target}}, {{model}}, {{platform}}, {{time}}. Por defecto, el formato de Discord.</small>
          </label>
          <label class="field">
            <span>Bot de Telegram (token)</span>
            <input type="text" name="telegram_bot_token" placeholder="123456789:AA..." value="{escape(str(st.get('telegram_bot_token', '')))}" />
            <small>Crea un bot con @BotFather y pega aquí su token para controlar la app desde el móvil (/estado, /grabar, /parar, /cola). Vacío = desactivado. Se aplica al reiniciar el motor.</small>
          </label>
          <label class="field">
            <span>Chat autorizado de Telegram</span>
            <input type="text" name="telegram_chat_id" placeholder="se descubre al escribir al bot" value="{escape(str(st.get('telegram_chat_id', '')))}" />
            <small>Vacío = el bot contesta a cualquier chat. Con un id fijado, a los demás les responde «No autorizado». Escribe al bot y te dirá el id si no coincide.</small>
          </label>
        </div>

        <div class="settings-actions"><button type="submit">Guardar ajustes</button></div>
      </form>
    """


def _merge_render_candidates(old_dir: Path, new_dir: Path) -> None:
    """Pasa las uniones pendientes al cambiar la carpeta temporal.

    Los v\u00eddeos ya renderizados esperan en `.render_candidates.json` para unirse con los
    cortes siguientes del mismo modelo. Si se cambia temp_dir sin migrar esa lista, la app
    dejar\u00eda de leerla y esas uniones no se har\u00edan nunca.
    """
    if not old_dir or not new_dir or old_dir.resolve() == new_dir.resolve():
        return
    src = old_dir / ".render_candidates.json"
    if not src.exists():
        return
    try:
        old = json.loads(src.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(old, list) or not old:
        return
    dst = new_dir / ".render_candidates.json"
    try:
        new = json.loads(dst.read_text(encoding="utf-8"))
        if not isinstance(new, list):
            new = []
    except (OSError, ValueError):
        new = []
    seen = {str(it.get("path", "")).lower() for it in new if isinstance(it, dict)}
    merged = list(new)
    for it in old:
        if not isinstance(it, dict):
            continue
        key = str(it.get("path", "")).lower()
        if key and key not in seen:
            merged.append(it)
            seen.add(key)
    if len(merged) == len(new):
        return
    from core.atomic_io import write_json_atomic
    write_json_atomic(dst, merged, indent=1)


def apply_settings_mapping(config_mgr: ConfigManager, form, manage_autostart: bool = True) -> tuple[str, list[str]]:
    """Valida y guarda los ajustes. `form` es un mapping (formulario o JSON):
    las casillas cuentan como activas si la clave existe. Devuelve (mensaje, avisos)."""
    config_mgr.reload()
    st = config_mgr.data["settings"]

    def num(name: str, lo: float, hi: float, default: float) -> float:
        if form.get(name) is None:
            return float(st.get(name, default))
        try:
            return max(lo, min(hi, float(str(form.get(name)).replace(",", "."))))
        except ValueError:
            return float(st.get(name, default))

    st["merge_gap_minutes"] = num("merge_gap_minutes", 0, 240, 10)
    st["min_recording_seconds"] = num("min_recording_seconds", 0, 3600, 0)
    st["min_free_gb"] = num("min_free_gb", 0, 10000, 20)
    st["max_concurrent_renders"] = int(num("max_concurrent_renders", 1, 4, 2))
    st["max_concurrent_recordings"] = int(num("max_concurrent_recordings", 0, 500, 0))
    mode = str(form.get("render_mode", st.get("render_mode", "copy")) or "copy").lower()
    st["render_mode"] = mode if mode in ("copy", "nvenc") else "copy"
    # Decodificación al recodificar: "auto" (GPU) u "off" (procesador). Si el formulario no
    # trae el campo (llamadas de la API), se queda como está.
    hv = form.get("hwaccel", None)
    if isinstance(hv, str) and hv.strip():
        st["hwaccel"] = "off" if hv.strip().lower() in ("off", "no", "0", "false") else "auto"
    st["stall_seconds"] = num("stall_seconds", 0, 3600, 90)
    st["check_interval_seconds"] = num("check_interval_seconds", 10, 600, 30)
    st["viewers_refresh_seconds"] = int(num("viewers_refresh_seconds", 0, 3600, 30))
    quality = str(form.get("recording_quality", st.get("recording_quality", "best")) or "best").strip().lower()
    if quality not in ("best", "bitrate") and not (quality.rstrip("p").isdigit() and 100 <= int(quality.rstrip("p")) <= 4320):
        quality = "best"
    st["recording_quality"] = quality
    path_warnings = []
    paths_cfg = config_mgr.data["paths"]
    for key, label in (("output_dir", "grabaciones"), ("temp_dir", "temporales")):
        val = str(form.get(key, "") or "").strip().strip('"')
        if val and val != paths_cfg.get(key):
            try:
                Path(val).mkdir(parents=True, exist_ok=True)
                if key == "temp_dir":
                    old_val = str(paths_cfg.get(key) or "").strip()
                    if old_val:
                        _merge_render_candidates(Path(old_val), Path(val))
                        # Guardar la carpeta anterior mientras pueda tener sesiones a medias.
                        norm = lambda s: os.path.normcase(str(Path(s)))
                        prev = paths_cfg.get("previous_temp_dirs") or []
                        if isinstance(prev, str):
                            prev = [prev]
                        prev = [str(p) for p in prev if str(p or "").strip()]
                        prev = [p for p in prev if norm(p) not in (norm(val), norm(old_val))]
                        prev.append(old_val)
                        paths_cfg["previous_temp_dirs"] = prev
                paths_cfg[key] = val
            except OSError:
                path_warnings.append(i18n.tr("no se pudo usar la carpeta de {label} «{val}»", label=i18n.tr(label), val=val))
    ff = str(form.get("ffmpeg_path", "") or "").strip().strip('"')
    from core.config_manager import bundled_ffmpeg
    if "ffmpeg_path" in form and not ff and bundled_ffmpeg():
        paths_cfg["ffmpeg_path"] = bundled_ffmpeg()  # vacío = integrado
    elif ff and ff != paths_cfg.get("ffmpeg_path"):
        if Path(ff).is_file():
            paths_cfg["ffmpeg_path"] = ff
        else:
            path_warnings.append(i18n.tr("no existe ffmpeg en «{ff}»", ff=ff))
    st["cleanup_max_age_days"] = num("cleanup_max_age_days", 0, 3650, 0)
    st["cleanup_max_gb_per_model"] = num("cleanup_max_gb_per_model", 0, 100000, 0)
    for key, label in (("proxy_url", "proxy"), ("webhook_url", "webhook")):
        val = str(form.get(key, st.get(key, "")) or "").strip()
        if val and not val.lower().startswith(("http://", "https://")):
            path_warnings.append(i18n.tr("la dirección del {label} debe empezar por http:// o https://", label=label))
        elif val:
            st[key] = val
        else:
            st[key] = ""
    if form.get("dns_servers") is not None:
        import ipaddress
        servers = str(form.get("dns_servers") or "").replace(",", " ").split()
        bad = []
        for server in servers:
            try:
                ipaddress.ip_address(server)
            except ValueError:
                bad.append(server)
        if bad:
            path_warnings.append(i18n.tr("no son direcciones IP de DNS válidas: {bad}", bad=", ".join(bad)))
        else:
            st["dns_servers"] = " ".join(servers)
    from core.webhooks import DEFAULT_TEMPLATE
    st["webhook_template"] = str(form.get("webhook_template", st.get("webhook_template", "")) or "").strip() or DEFAULT_TEMPLATE
    codec = str(form.get("video_codec", st.get("video_codec", "h264")) or "h264").lower()
    st["video_codec"] = codec if codec in CODECS else "h264"
    st["watermark_text"] = str(form.get("watermark_text", st.get("watermark_text", "")) or "").strip()[:64]
    template = str(form.get("filename_template", st.get("filename_template", "")) or "").strip()[:200]
    st["filename_template"] = template or filenames.DEFAULT_FILENAME_TEMPLATE
    st["folder_per_model"] = form.get("folder_per_model") is not None
    launch = str(form.get("recording_on_launch", st.get("recording_on_launch", "off")))
    st["recording_on_launch"] = launch if launch in ("off", "on", "last") else "off"
    channel = str(form.get("update_channel", st.get("update_channel", "stable")) or "stable").lower()
    st["update_channel"] = channel if channel in ("stable", "beta") else "stable"
    for flag in ("notify_on_live", "notify_on_render", "close_to_tray", "focus_new_models",
             "download_posts", "posts_redownload_missing", "viewers_exact"):
        st[flag] = form.get(flag) is not None
    st["low_priority"] = form.get("low_priority") is not None
    st["record_schedule_enabled"] = form.get("record_schedule_enabled") is not None
    from core.schedule import parse_hhmm
    for key, default in (("record_schedule_from", "00:00"), ("record_schedule_to", "08:00")):
        raw = str(form.get(key, st.get(key, default)) or "").strip()
        st[key] = raw if parse_hhmm(raw) else str(st.get(key, default))
    if st["record_schedule_enabled"] and parse_hhmm(st["record_schedule_from"]) == parse_hhmm(st["record_schedule_to"]):
        st["record_schedule_enabled"] = False
        path_warnings.append(i18n.tr("el horario de grabación tenía la misma hora de inicio y fin; se desactivó"))
    st["post_action_command"] = str(form.get("post_action_command", st.get("post_action_command", "")) or "").strip()[:500]
    for key in ("telegram_bot_token", "telegram_chat_id"):
        st[key] = str(form.get(key, st.get(key, "")) or "").strip()[:200]
    config_mgr.save()

    msg = i18n.tr("Ajustes guardados.")
    if manage_autostart and system_utils.autostart_supported():
        want = form.get("start_with_windows") is not None
        if want != system_utils.is_autostart_enabled():
            now_on = system_utils.set_autostart(want)
            msg += i18n.tr(" Arranque con Windows activado." if now_on else " Arranque con Windows desactivado.")
    if path_warnings:
        msg += i18n.tr(" Ojo: {warnings} (se mantiene la ruta anterior).", warnings="; ".join(path_warnings))
    return msg, path_warnings


def create_web_app(
    config_mgr: ConfigManager,
    session_mgr: SessionManager,
    render_queue: asyncio.Queue,
    post: Any | None = None,
) -> web.Application:
    parse_stream_url = _parse_url_fn()

    async def index(request: web.Request) -> web.Response:
        try:
            return await _index_impl(request)
        except web.HTTPException:
            raise
        except Exception:
            import traceback
            print(i18n.tr("[!] Error generando el panel:\n{detail}", detail=traceback.format_exc()))
            return web.Response(
                text=(
                    '<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="3">'
                    '<body style="background:#0f1115;color:#e6e8ef;font-family:system-ui;padding:24px">'
                    + i18n.tr("Actualizando panel… (error temporal, se reintenta solo)") + "</body>"
                ),
                content_type="text/html",
            )

    async def _index_impl(request: web.Request) -> web.Response:
        nonlocal parse_stream_url
        if not callable(parse_stream_url):
            parse_stream_url = _parse_url_fn()

        banner_type = request.query.get("msg_type", "")
        banner_text = request.query.get("msg", "")
        banner_html = ""
        if banner_text:
            cls = "msg-warn" if banner_type == "warn" else "msg-ok"
            banner_html = f'<div class="{cls}">{escape(banner_text)}</div>'
        if getattr(session_mgr, "disk_warning", None):
            banner_html += f'<div class="msg-warn">{escape(i18n.tr(session_mgr.disk_warning))}</div>'
        if getattr(session_mgr, "schedule_paused", None):
            banner_html += f'<div class="msg-warn">{escape(i18n.tr("Grabación en pausa: {schedule_paused}", schedule_paused=i18n.tr(session_mgr.schedule_paused)))}</div>'

        config_mgr.reload()
        temp_root = Path(config_mgr.data["paths"]["temp_dir"])
        _OUTPUT_DIR_FOR_HISTORY[:] = [Path(config_mgr.data["paths"]["output_dir"])]
        ffmpeg_bin = _resolve_ffmpeg_bin(config_mgr)
        ffprobe_bin = _resolve_ffprobe_bin(ffmpeg_bin)
        active_sessions = [k for k, t in session_mgr.active_sessions.items() if not t.done()]
        active_rows_data = _collect_active_sessions(temp_root, session_mgr)

        thumb_url_by_session = {}
        active_rows_html_parts = []
        cache_bust = int(time.time() // 20)
        # Generar miniaturas en paralelo (antes iban una a una y la página tardaba >10 s)
        thumb_files = await asyncio.gather(*[
            _ensure_session_thumb(temp_root, r["name"], ffmpeg_bin, min_age_sec=20.0,
                                  session_dir=Path(r["dir"]) if r.get("dir") else None)
            for r in active_rows_data
        ])
        for r, thumb_file in zip(active_rows_data, thumb_files):
            if thumb_file is not None and thumb_file.exists():
                src_url = f"/thumb/{quote(r['name'])}?t={cache_bust}"
                thumb_url_by_session[r["name"]] = src_url
                thumb_html = (
                    '<div class="thumb-box">'
                    f'  <img src="{escape(src_url)}" alt="{escape(r["name"])}" loading="lazy" />'
                    "</div>"
                )
            else:
                thumb_html = '<div class="thumb-box"><span class="thumb-empty">Sin frame</span></div>'

            active_rows_html_parts.append(
                "<tr><td>"
                f"{thumb_html}</td>"
                f'<td class="session-cell" title="{escape(r["name"])}">{escape(r["name"])}</td>'
                f'<td class="num-col">{escape(r["media"])}</td>'
                f'<td class="num-col">{escape(r["mb"])}</td>'
                f'<td class="num-col {_age_class(r["age"])}" title="Tiempo desde el último segmento recibido">'
                f'{_format_age(r["age"])}</td></tr>'
            )


        active_rows_html = (
            "".join(active_rows_html_parts)
            or '<tr><td colspan="5" class="muted">Sin grabaciones activas ahora mismo</td></tr>'
        )

        total_nvenc, nvenc_data = await _extract_nvenc_progress(
            session_mgr, render_queue, temp_root, ffprobe_bin, post=post)
        if nvenc_data:
            nvenc_parts = []
            for item in nvenc_data:
                pct = item["pct"]
                is_working = bool(item["is_working"])
                if not is_working:
                    bar_html = '<div class="progress-waiting"></div>'
                elif pct is not None:
                    bar_html = f'<div class="progress-fill" style="width: {pct:.1f}%;"></div>'
                else:
                    bar_html = '<div class="progress-indeterminate"></div>'

                card_cls = "nvenc-item is-working" if is_working else "nvenc-item"
                pct_cls = "nvenc-pct" if is_working else "nvenc-pct queued"
                elapsed_cls = "nvenc-elapsed-active" if is_working else ""

                nvenc_parts.append(
                    f'<div class="{card_cls}">'
                    '  <div class="nvenc-top">'
                    f'    <span class="nvenc-name" title="{escape(item["name"])}">{escape(item["name"])}</span>'
                    f'    <span class="{pct_cls}">{escape(item["label"])}</span>'
                    "  </div>"
                    '  <div class="nvenc-meta">'
                    f'    <span class="{elapsed_cls}">{escape(item["elapsed_str"])}</span>'
                    f'    <span>{escape(item["duration_str"])}</span>'
                    "  </div>"
                    f'  <div class="progress-track">{bar_html}</div>'
                    "</div>"
                )
            nvenc_items_html = "".join(nvenc_parts)
        else:
            nvenc_items_html = '<div class="muted">Cola de render vacía</div>'

        combined = []
        for m in models_store.get_store().all():
            key = m.key
            state = _model_state(session_mgr, key, active_sessions)
            combined.append((m.platform, m.username, "models.db", state))

        combined.sort(
            key=lambda item: (
                _format_platform_heading(item[0]),
                0 if item[3] == "Grabando" else 1,
                item[1].lower(),
            )
        )

        if combined:
            grouped = {}
            for item in combined:
                heading = _format_platform_heading(item[0])
                grouped.setdefault(heading, []).append(item)

            group_html_parts = []
            for heading, group_items in grouped.items():
                cards_parts = []
                for p, u, src, st in group_items:
                    live_thumb_html = ""
                    if st == "Grabando":
                        latest_sess = _find_latest_session_for_model(active_rows_data, p, u)
                        if latest_sess and latest_sess in thumb_url_by_session:
                            t_url = thumb_url_by_session[latest_sess]
                            live_thumb_html = (
                                '<div class="model-thumb">'
                                f'  <img src="{escape(t_url)}" alt="{escape(u)}" loading="lazy" />'
                                "</div>"
                            )
                        elif latest_sess:
                            live_thumb_html = (
                                '<div class="model-thumb">'
                                f'  <img src="{escape(f"/thumb/{quote(latest_sess)}?t={cache_bust}")}" alt="{escape(u)}" loading="lazy" />'
                                "</div>"
                            )
                    m_key = f"{p.lower()}::{u.lower()}"
                    is_paused = not models_store.get_store().is_enabled(m_key)
                    wants_bell = models_store.get_store().wants_notify(m_key)
                    badge_cls = {"Grabando": "badge-live", "Pausado": "badge-paused", "No grabable": "badge-blocked"}.get(st, "badge-idle")
                    badge_title = i18n.tr(session_mgr.unrecordable.get(m_key, "")) if st == "No grabable" else ""
                    hidden = (
                        f'<input type="hidden" name="platform" value="{escape(p)}" />'
                        f'<input type="hidden" name="username" value="{escape(u)}" />'
                    )
                    remove_confirm = i18n.tr("¿Quitar {user} ({platform}) de la lista? No borra vídeos.",
                                             user=u, platform=p)
                    actions_html = (
                        '<div class="model-actions">'
                        f'<form method="post" action="/model/notify">{hidden}'
                        f'<button type="submit" class="icon-btn{" on" if wants_bell else ""}" '
                        f'title="{escape(i18n.tr("Quitar aviso" if wants_bell else "Avisarme cuando se conecte"))}">{_ICON_BELL}</button></form>'
                        f'<form method="post" action="/model/pause">{hidden}'
                        f'<button type="submit" class="icon-btn" '
                        f'title="{escape(i18n.tr("Reanudar vigilancia de este modelo" if is_paused else "Pausar solo este modelo"))}">'
                        f'{_ICON_PLAY if is_paused else _ICON_PAUSE}</button></form>'
                        f'<form method="post" action="/model/remove" '
                        f'data-confirm="{escape(remove_confirm)}" onsubmit="return confirm(this.dataset.confirm);">{hidden}'
                        f'<button type="submit" class="icon-btn danger" title="{escape(i18n.tr("Quitar de la lista"))}">{_ICON_TRASH}</button></form>'
                        "</div>"
                    )
                    cards_parts.append(
                        f'<div class="model-item{" is-paused" if is_paused else ""}" data-user="{escape(u.lower())}">'
                        '  <div class="model-left">'
                        f"    {live_thumb_html}"
                        '    <div class="model-main">'
                        f'      <span class="model-user" title="{escape(u)}">{escape(u)}</span>'
                        f'      <span class="model-meta">{escape(p)} • {escape(src)}</span>'
                        "    </div>"
                        "  </div>"
                        '  <div class="model-right">'
                        f'    <span class="badge {badge_cls}" title="{escape(badge_title)}">{escape(st)}</span>'
                        f"    {actions_html}"
                        "  </div>"
                        "</div>"
                    )
                group_html_parts.append(
                    '<div class="platform-group">'
                    '  <div class="platform-header">'
                    f'    <span class="platform-title">{escape(heading)}</span>'
                    f'    <span class="platform-count">{len(group_items)}</span>'
                    "  </div>"
                    f'  <div class="models-grid">{"".join(cards_parts)}</div>'
                    "</div>"
                )
            model_groups_html = "".join(group_html_parts)
        else:
            model_groups_html = '<div class="muted">No hay modelos configuradas</div>'

        html_out = (
            HTML_TEMPLATE.replace("__BANNER__", banner_html)
            .replace("__ACTIVE_COUNT__", str(len(active_sessions)))
            .replace("__QUEUE_COUNT__", str(total_nvenc))
            .replace("__ACTIVE_ROWS__", active_rows_html)
            .replace("__NVENC_ITEMS__", nvenc_items_html)
            .replace("__TOTAL_MODELS__", str(len(combined)))
            .replace("__MODEL_GROUPS__", model_groups_html)
            .replace("__REC_CONTROL__", _render_rec_control(session_mgr, len(combined)))
            .replace("__DISK_PILLS__", _disk_pills_html(config_mgr))
            .replace("__SETTINGS_FORM__", _settings_form_html(config_mgr))
            .replace("__MERGE_INFO__", _merge_info_html(config_mgr))
            .replace("__LOG_ERRORS__", str(log_buffer.error_count()))
            .replace("__LOG_LINES__", _log_lines_html())
            .replace("__RENDER_HISTORY__", _render_history_html(session_mgr))
        )
        return web.Response(text=i18n.tr_html(html_out), content_type="text/html")

    async def recover_temp_handler(request: web.Request) -> web.Response:
        added = await recover_orphan_temp_sessions(config_mgr, session_mgr, render_queue, idle_seconds=5.0)
        if added:
            msg = quote(i18n.tr("Encoladas {n} sesiones temporales para renderizar.", n=len(added)))
            raise web.HTTPFound(f"/?msg_type=ok&msg={msg}")
        raise web.HTTPFound("/?msg_type=warn&msg=" + quote(i18n.tr("No hay sesiones temporales pendientes por encolar.")))

    async def get_thumb(request: web.Request) -> web.Response:
        session_name = request.match_info.get("session_name", "")
        safe_name = Path(session_name).name
        if safe_name != session_name or safe_name.startswith("test_"):
            raise web.HTTPNotFound()

        config_mgr.reload()
        temp_root = Path(config_mgr.data["paths"]["temp_dir"])
        thumb_path = temp_root / ".thumbs" / f"{safe_name}.jpg"
        if not thumb_path.exists():
            ffmpeg_bin = _resolve_ffmpeg_bin(config_mgr)
            # La sesión puede seguir en la carpeta temporal anterior si se cambió el ajuste.
            sdir = next(
                (Path(p) for p in getattr(session_mgr, "session_dirs", {}).values()
                 if Path(p).name == safe_name),
                None,
            )
            thumb_path = await _ensure_session_thumb(temp_root, safe_name, ffmpeg_bin,
                                                     min_age_sec=0.0, session_dir=sdir)

        if not thumb_path or not thumb_path.exists():
            raise web.HTTPNotFound()

        return web.Response(
            body=thumb_path.read_bytes(),
            content_type="image/jpeg",
            headers={"Cache-Control": "no-store"},
        )

    async def add_model(request: web.Request) -> web.Response:
        nonlocal parse_stream_url
        if not callable(parse_stream_url):
            parse_stream_url = _parse_url_fn()

        form = await request.post()
        raw_input = str(form.get("raw_input", "")).strip()
        fallback_platform = str(form.get("platform", "Chaturbate")).strip()

        if not raw_input:
            raise web.HTTPFound("/?msg_type=warn&msg=" + quote(i18n.tr("Introduce un enlace o nombre de usuario")))

        if "." in raw_input or "/" in raw_input:
            parsed = parse_stream_url(raw_input)
        else:
            parsed = (fallback_platform, raw_input.lstrip("@"))

        if not parsed or not parsed[1]:
            raise web.HTTPFound("/?msg_type=warn&msg=" + quote(i18n.tr("No se pudo interpretar la plataforma o el usuario")))

        platform, username = parsed[0].strip(), parsed[1].strip()
        existing_source = _find_existing_entry(platform, username)
        if existing_source:
            msg = i18n.tr("Aviso: {username} ({platform}) ya está registrado en {existing}.", username=username, platform=platform, existing=existing_source)
            raise web.HTTPFound(f"/?msg_type=warn&msg={quote(msg)}")

        try:
            models_store.get_store().add(platform, username)
        except ValueError:
            raise web.HTTPFound("/?msg_type=warn&msg=" + quote(i18n.tr("Nombre de usuario o plataforma no válido")))

        msg = i18n.tr("Añadido {username} ({platform}) a models.db.", username=username, platform=platform)
        raise web.HTTPFound(f"/?msg_type=ok&msg={quote(msg)}")

    async def recording_start(request: web.Request) -> web.Response:
        session_mgr.start_recording()
        print(i18n.tr("[~] Vigilancia y grabación INICIADAS desde el panel."))
        raise web.HTTPFound("/?msg_type=ok&msg=" + quote(i18n.tr("Vigilancia y grabación iniciadas.")))

    async def recording_stop(request: web.Request) -> web.Response:
        n = session_mgr.active_count()
        session_mgr.stop_recording()
        print(i18n.tr("[~] Vigilancia y grabación DETENIDAS desde el panel ({n} grabación(es) cortadas).", n=n))
        if post is not None:
            try:
                import main as _main
                _main.schedule_postprocess(post, session_mgr, render_queue, config_mgr)
            except Exception:
                pass
        msg = i18n.tr("Vigilancia detenida.")
        if n:
            msg += i18n.tr(" {n} grabación(es) cerrándose; pasarán a la cola de render.", n=n)
        raise web.HTTPFound("/?msg_type=ok&msg=" + quote(msg))

    async def _model_from_form(request: web.Request) -> tuple[str, str, str]:
        form = await request.post()
        plat = str(form.get("platform", "")).strip()
        user = str(form.get("username", "")).strip()
        return plat, user, f"{plat.lower()}::{user.lower()}"

    async def model_pause(request: web.Request) -> web.Response:
        plat, user, key = await _model_from_form(request)
        paused = not models_store.get_store().toggle_enabled(key)
        msg = i18n.tr("{user} ({plat}) pausado: no se vigilará.", user=user, plat=plat) if paused else i18n.tr("{user} ({plat}) se vuelve a vigilar.", user=user, plat=plat)
        raise web.HTTPFound("/?msg_type=ok&msg=" + quote(msg))

    async def model_notify(request: web.Request) -> web.Response:
        plat, user, key = await _model_from_form(request)
        on = models_store.get_store().toggle_notify(key)
        msg = i18n.tr("Te avisaré cuando {user} ({plat}) se conecte.", user=user, plat=plat) if on else i18n.tr("Aviso desactivado para {user} ({plat}).", user=user, plat=plat)
        if on and not config_mgr.data["settings"].get("notify_on_live", True):
            msg += i18n.tr(" (Ojo: los avisos de directo están desactivados en Ajustes.)")
        raise web.HTTPFound("/?msg_type=ok&msg=" + quote(msg))

    async def model_remove(request: web.Request) -> web.Response:
        plat, user, key = await _model_from_form(request)
        removed = _remove_model_everywhere(plat, user)
        session_mgr.state.forget(key)
        if not removed:
            raise web.HTTPFound("/?msg_type=warn&msg=" + quote(i18n.tr("No se encontró {user} ({plat}) en la lista.", user=user, plat=plat)))
        msg = i18n.tr("Quitado {user} ({plat}) de {where}.", user=user, plat=plat, where=" y ".join(removed))
        if key in {k for k, t in session_mgr.active_sessions.items() if not t.done()}:
            msg += i18n.tr(" La grabación en curso terminará cuando acabe el directo.")
        raise web.HTTPFound("/?msg_type=ok&msg=" + quote(msg))

    async def notify_test(request: web.Request) -> web.Response:
        if callable(getattr(session_mgr, "notifier", None)):
            session_mgr.notify("StreamRecorder", i18n.tr("Así se verán los avisos."))
            msg = i18n.tr("Aviso de prueba enviado: debería aparecer en la esquina de la pantalla.")
        else:
            msg = i18n.tr("Los avisos de Windows solo funcionan en StreamRecorderStudio.exe.")
        raise web.HTTPFound("/?tab=settings&msg_type=ok&msg=" + quote(msg))

    def _lib_dirs() -> tuple[Path, Path, str]:
        out = Path(config_mgr.data["paths"]["output_dir"])
        tmp = Path(config_mgr.data["paths"]["temp_dir"])
        return out, tmp, str(config_mgr.data["paths"].get("ffmpeg_path") or "ffmpeg")

    def _fmt_size(n: float) -> str:
        return f"{n / 1024 ** 3:.2f} GB" if n >= 1024 ** 3 else f"{n / 1024 ** 2:.0f} MB"

    def _lib_item(v, out: Path, d: float | None, favs: set[str], seen: set[str] | None = None,
                  tag_map: dict[str, list[str]] | None = None) -> dict:
        plat, _, user = v.model.partition("::")
        tag = {"chaturbate": "Chaturbate", "stripchat": "Stripchat", "amateurtv": "AmateurTV", "camsoda": "CamSoda"}.get(plat, plat.capitalize())
        shown_user = str(v.username or user)
        rel = v.path.relative_to(out).as_posix()
        return {
            "p": rel,
            "name": v.path.name,
            "user": shown_user,
            "platform": tag,
            "date": time.strftime("%d/%m/%Y %H:%M", time.localtime(v.start)),
            "duration": _format_duration(d),
            "size": _fmt_size(v.size),
            "dur_s": d,
            "bytes": v.size,
            "fav": rel.lower() in favs,
            "seen": rel.lower() in seen if seen is not None else None,
            "tags": (tag_map or {}).get(rel.lower(), []),
        }

    async def library_items(request: web.Request) -> web.Response:
        """Datos de unos vídeos concretos (p=ruta, repetido), en ese orden; los que ya no existen se omiten."""
        out, tmp, ffmpeg = _lib_dirs()
        favs = await asyncio.to_thread(favorites.load)
        seen = await asyncio.to_thread(watched.load)
        tag_map = await asyncio.to_thread(tags.load)
        items = []
        index = await asyncio.to_thread(filenames.load_index, out)
        for rel in request.query.getall("p", [])[:500]:
            v = await asyncio.to_thread(library.resolve_library_video, out, rel, index)
            if v is None:
                continue
            d = await asyncio.to_thread(library.video_duration, v, ffmpeg, tmp / ".library_durations.json")
            items.append(_lib_item(v, out, d, favs, seen, tag_map))
        return web.json_response({"items": items})

    async def library_watched(request: web.Request) -> web.Response:
        """Marca (o desmarca) vídeos como vistos: {ps: [rutas], on: true}."""
        try:
            body = await request.json()
        except Exception:
            body = {}
        ps = [str(p) for p in (body.get("ps") or ([body["p"]] if body.get("p") else []))][:5000]
        n = await asyncio.to_thread(watched.mark, ps, bool(body.get("on", True)))
        return web.json_response({"ok": True, "changed": n})

    async def library_tags(request: web.Request) -> web.Response:
        """GET: todas las etiquetas usadas. POST {p, tags}: reemplaza las de un vídeo."""
        if request.method == "GET":
            return web.json_response({"tags": await asyncio.to_thread(tags.all_tags)})
        out, _, _ = _lib_dirs()
        try:
            body = await request.json()
        except Exception:
            body = {}
        p = await asyncio.to_thread(library.resolve_library_path, out, str(body.get("p", "")))
        if p is None:
            return web.json_response({"ok": False, "msg": i18n.tr("Ese vídeo ya no existe.")})
        rel = p.relative_to(out.resolve()).as_posix()
        result = await asyncio.to_thread(tags.set_tags, rel, body.get("tags") or [])
        return web.json_response({"ok": True, "tags": result})

    async def library_playlists(request: web.Request) -> web.Response:
        """Listas de reproducción. Con ?name= devuelve también los vídeos de esa lista (los que existen)."""
        out, tmp, ffmpeg = _lib_dirs()
        lists = await asyncio.to_thread(playlists.load)
        name = request.query.get("name", "").strip().lower()
        res = []
        for pl in lists:
            entry = {"name": pl["name"], "count": len(pl["items"])}
            if name and pl["name"].lower() == name:
                favs = await asyncio.to_thread(favorites.load)
                seen = await asyncio.to_thread(watched.load)
                tag_map = await asyncio.to_thread(tags.load)
                items = []
                index = await asyncio.to_thread(filenames.load_index, out)
                for rel in pl["items"]:
                    v = await asyncio.to_thread(library.resolve_library_video, out, rel, index)
                    if v is None:
                        continue
                    d = await asyncio.to_thread(library.video_duration, v, ffmpeg, tmp / ".library_durations.json")
                    items.append(_lib_item(v, out, d, favs, seen, tag_map))
                entry["items"] = items
                entry["count"] = len(items)
            res.append(entry)
        return web.json_response({"lists": res})

    async def library_playlist(request: web.Request) -> web.Response:
        """Cambios en una lista: {action: create|delete|rename|add|remove|move|export, name, ps, new_name, index, delta}."""
        try:
            body = await request.json()
        except Exception:
            body = {}
        action = str(body.get("action", ""))
        name = str(body.get("name", "")).strip()
        if action == "export":
            lists = await asyncio.to_thread(playlists.load)
            pl = next((x for x in lists if x["name"].lower() == name.lower()), None)
            if pl is None:
                return web.json_response({"ok": False, "msg": i18n.tr("Esa lista ya no existe.")})
            out, _, _ = _lib_dirs()
            safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", pl["name"]).strip(" .") or "playlist"
            dest = out / f"{safe}.m3u8"
            lines = ["#EXTM3U"]
            for rel in pl["items"]:
                p = out / rel
                if p.is_file():
                    lines.append(str(p))
            try:
                await asyncio.to_thread(dest.write_text, "\n".join(lines) + "\n", encoding="utf-8")
            except OSError as exc:
                return web.json_response({"ok": False, "msg": i18n.tr("No se pudo escribir la lista: {exc}", exc=exc)})
            return web.json_response({"ok": True, "msg": i18n.tr("Lista exportada a {dest}", dest=dest), "path": str(dest)})
        try:
            index, delta = int(body.get("index", 0)), int(body.get("delta", 0))
        except (TypeError, ValueError):
            index, delta = 0, 0
        ok_, msg = await asyncio.to_thread(
            playlists.apply, action, name,
            [str(p) for p in body.get("ps") or []], str(body.get("new_name", "")), index, delta,
        )
        return web.json_response({"ok": ok_, "msg": msg})

    # ---- vídeos basura: se revisa toda la biblioteca en segundo plano
    junk_state: dict = {"running": False, "done": 0, "total": 0, "found": [], "finished_at": None}

    async def _junk_scan() -> None:
        out, tmp, ffmpeg = _lib_dirs()
        cache_file = tmp / ".library_junk.json"
        try:
            videos = await asyncio.to_thread(library.list_videos, out)
            favs = await asyncio.to_thread(favorites.absolute_set, out)
            pending = await asyncio.to_thread(library.protected_paths, tmp)
            videos = [v for v in videos if str(v.path.resolve()).lower() not in favs | pending]
            junk_state.update(total=len(videos), done=0, found=[])
            durations: dict = {}
            sem = asyncio.Semaphore(2)  # el disco de grabaciones puede ser mecánico
            found = []

            async def one(v):
                async with sem:
                    cached_reasons = await asyncio.to_thread(library.junk_cached, v, cache_file)
                    if cached_reasons is not None:
                        r = cached_reasons
                    else:
                        duration = await asyncio.to_thread(library.video_duration, v, ffmpeg, tmp / ".library_durations.json")
                        durations[v.path] = duration
                        r = await asyncio.to_thread(library.junk_reasons, v, ffmpeg, duration, cache_file)
                junk_state["done"] += 1
                if r:
                    found.append((v, r))

            await asyncio.gather(*(one(v) for v in videos))
            await asyncio.to_thread(library.save_junk_cache, cache_file)
            found.sort(key=lambda x: x[0].start, reverse=True)
            missing_durations = [v for v, _ in found if v.path not in durations]
            if missing_durations:
                durations.update(await _durations_for(missing_durations, ffmpeg, tmp))
            junk_state["found"] = [
                {**_lib_item(v, out, durations.get(v.path), set()), "reasons": r} for v, r in found
            ]
            print(i18n.tr("[i] Revisión de vídeos basura: {found} de {total}.", found=len(found), total=len(videos)))
        except Exception as exc:
            print(i18n.tr("[!] Falló la revisión de vídeos basura: {exc}", exc=exc))
        finally:
            junk_state["running"] = False
            junk_state["finished_at"] = time.time()

    async def library_junk(request: web.Request) -> web.Response:
        if request.method == "POST" and not junk_state["running"]:
            junk_state.update(running=True, done=0, total=0, found=[])
            asyncio.get_running_loop().create_task(_junk_scan())
        found = junk_state["found"]
        if found:  # se quitan los que ya se han borrado
            out, _, _ = _lib_dirs()
            found = await asyncio.to_thread(lambda: [it for it in found if (out / it["p"]).exists()])
            junk_state["found"] = found
        found = [{**it, "reasons": [i18n.tr(r) for r in it.get("reasons") or []]} for it in found]
        return web.json_response({**junk_state, "found": found})

    async def library_favorite(request: web.Request) -> web.Response:
        out, _, _ = _lib_dirs()
        try:
            body = await request.json()
        except Exception:
            body = {}
        p = await asyncio.to_thread(library.resolve_library_path, out, str(body.get("p", "")))
        if p is None:
            return web.json_response({"ok": False, "msg": i18n.tr("Ese vídeo ya no existe.")})
        rel = p.relative_to(out.resolve()).as_posix() if p.is_absolute() else str(body.get("p"))
        on = await asyncio.to_thread(favorites.set_fav, rel, bool(body.get("on", True)))
        return web.json_response({"ok": True, "fav": on})

    async def library_list(request: web.Request) -> web.Response:
        """Vídeos de la biblioteca con filtros y orden.
        Parámetros: q, platform, sort (date_desc|date_asc|dur_desc|dur_asc|size_desc|size_asc|name),
        dur_min/dur_max (segundos), size_min/size_max (bytes), since (epoch), limit."""
        out, tmp, ffmpeg = _lib_dirs()
        qp = request.query

        def num(name: str) -> float | None:
            try:
                v = float(qp.get(name, ""))
                return v if v >= 0 else None
            except ValueError:
                return None

        try:
            limit = max(1, min(2000, int(qp.get("limit", "60"))))
        except ValueError:
            limit = 60
        q = qp.get("q", "").strip().lower()
        platform = qp.get("platform", "").strip().lower()
        sort = qp.get("sort", "date_desc")
        dur_min, dur_max = num("dur_min"), num("dur_max")
        size_min, size_max, since = num("size_min"), num("size_max"), num("since")
        only_fav = qp.get("fav", "") in ("1", "true", "yes")
        seen_filter = qp.get("seen", "")  # "0" = sin ver, "1" = vistos
        tag_filter = qp.get("tag", "").strip().lower()

        videos = await asyncio.to_thread(library.list_videos, out)
        await asyncio.to_thread(library.prune_caches, videos, tmp, output_dir=out)
        favs = await asyncio.to_thread(favorites.load)
        seen = await asyncio.to_thread(watched.load)
        tag_map = await asyncio.to_thread(tags.load)
        total_bytes = sum(v.size for v in videos)
        rel_of = lambda v: v.path.relative_to(out).as_posix().lower()

        def matches_q(v, q: str) -> bool:
            """Búsqueda libre: modelo, nombre de archivo, fecha o tamaño."""
            if not q:
                return True
            if q in v.model.split("::")[-1] or q in v.path.name.lower():
                return True
            if q in time.strftime("%d/%m/%Y %H:%M", time.localtime(v.start)).lower():
                return True
            if q in time.strftime("%Y-%m-%d", time.localtime(v.start)):
                return True
            return q in _fmt_size(v.size).lower()

        matched = [
            v for v in videos
            if (not only_fav or rel_of(v) in favs)
            and (seen_filter not in ("0", "1") or (rel_of(v) in seen) == (seen_filter == "1"))
            and matches_q(v, q)
            and (not tag_filter or tag_filter in [x.lower() for x in tag_map.get(rel_of(v), [])])
            and (not platform or v.model.split("::")[0] == platform)
            and (size_min is None or v.size >= size_min)
            and (size_max is None or v.size < size_max)
            and (since is None or v.start >= since)
        ]

        cache_file = tmp / ".library_durations.json"
        sem = asyncio.Semaphore(6)

        async def dur(v):
            async with sem:
                return await asyncio.to_thread(library.video_duration, v, ffmpeg, cache_file)

        # La duración solo se mide para todos si hace falta (filtrar u ordenar por duración); está en caché
        need_all_durations = sort in ("dur_desc", "dur_asc") or dur_min is not None or dur_max is not None
        durations: dict = {}
        if need_all_durations:
            for v, d in zip(matched, await asyncio.gather(*(dur(v) for v in matched))):
                durations[v.path] = d
            matched = [
                v for v in matched
                if (dur_min is None or (durations[v.path] or 0) >= dur_min)
                and (dur_max is None or (durations[v.path] or 0) < dur_max)
            ]

        sorters = {
            "date_desc": (lambda v: v.start, True),
            "date_asc": (lambda v: v.start, False),
            "size_desc": (lambda v: v.size, True),
            "size_asc": (lambda v: v.size, False),
            "dur_desc": (lambda v: durations.get(v.path) or 0, True),
            "dur_asc": (lambda v: durations.get(v.path) or 0, False),
            "name": (lambda v: v.path.name.lower(), False),
            # Por modelo (A-Z) y, dentro de cada una, la más reciente primero
            "model": (lambda v: (v.model.split("::")[-1], -v.start), False),
        }
        if sort == "random":
            # Aleatorio pero estable mientras no cambie la semilla (para que «Mostrar más» no repita)
            import random as _random
            rng = _random.Random(qp.get("seed", "0"))
            matched.sort(key=lambda v: v.path.name)
            rng.shuffle(matched)
        else:
            key, reverse = sorters.get(sort, sorters["date_desc"])
            matched.sort(key=key, reverse=reverse)
        page = matched[:limit]
        missing = [v for v in page if v.path not in durations]
        for v, d in zip(missing, await asyncio.gather(*(dur(v) for v in missing))):
            durations[v.path] = d
        if await asyncio.to_thread(library.duration_cache_dirty):
            await asyncio.to_thread(library.save_duration_cache, cache_file)

        items = [_lib_item(v, out, durations.get(v.path), favs, seen, tag_map) for v in page]
        return web.json_response({
            "items": items, "matched": len(matched), "total": len(videos), "total_size": _fmt_size(total_bytes),
            "matched_size": _fmt_size(sum(v.size for v in matched)),
            "tags": await asyncio.to_thread(tags.all_tags),
        })

    async def library_thumb(request: web.Request) -> web.Response:
        out, tmp, ffmpeg = _lib_dirs()
        v = library.resolve_library_video(out, request.query.get("p", ""))
        if v is None:
            raise web.HTTPNotFound()
        thumbs_dir = tmp / ".libthumbs"
        thumb = await asyncio.to_thread(library.thumb_path, v, thumbs_dir)
        if not await asyncio.to_thread(_cached_file_nonempty, thumb):
            # Solo se consulta la duración si hay que generar la miniatura (evita ffprobe innecesario).
            d = await asyncio.to_thread(library.video_duration, v, ffmpeg, tmp / ".library_durations.json")
            thumb = await asyncio.to_thread(library.make_thumb, v, ffmpeg, thumbs_dir, d)
        if thumb is None or not await asyncio.to_thread(thumb.exists):
            raise web.HTTPNotFound()
        return web.Response(body=await asyncio.to_thread(thumb.read_bytes), content_type="image/jpeg",
                            headers={"Cache-Control": "max-age=86400"})

    async def library_frame(request: web.Request) -> web.Response:
        """Miniatura de un segundo concreto, para la vista previa de la línea de tiempo."""
        out, tmp, ffmpeg = _lib_dirs()
        v = library.resolve_library_video(out, request.query.get("p", ""))
        if v is None:
            raise web.HTTPNotFound()
        try:
            at = float(request.query.get("t", "0"))
        except ValueError:
            at = 0.0
        frame = await asyncio.to_thread(library.make_frame, v, ffmpeg, tmp / ".libframes", at)
        if frame is None:
            raise web.HTTPNotFound()
        return web.Response(body=await asyncio.to_thread(frame.read_bytes), content_type="image/jpeg",
                            headers={"Cache-Control": "max-age=86400"})

    async def library_video(request: web.Request) -> web.StreamResponse:
        out, _, _ = _lib_dirs()
        p = library.resolve_library_path(out, request.query.get("p", ""))
        if p is None:
            raise web.HTTPNotFound()
        return web.FileResponse(p, headers={"Content-Type": "video/mp4", "Cache-Control": "no-store"})

    async def library_action(request: web.Request) -> web.Response:
        out, tmp, _ = _lib_dirs()
        try:
            body = await request.json()
        except Exception:
            body = {}
        p = library.resolve_library_path(out, str(body.get("p", "")))
        action = str(body.get("action", ""))
        if p is None:
            return web.json_response({"ok": False, "msg": i18n.tr("Ese vídeo ya no existe o no es de la app.")})
        try:
            if action == "play":
                os.startfile(str(p))  # reproductor predeterminado de Windows
            elif action == "folder":
                subprocess.Popen(["explorer", "/select,", str(p)])
            elif action == "delete":
                if str(p.resolve()).lower() in library.protected_paths(tmp):
                    return web.json_response({"ok": False, "msg": i18n.tr("Ese vídeo está pendiente de unirse con otro trozo; espera a que termine.")})
                p.unlink()
                try:
                    filenames.remove_output(out, p)
                except OSError:
                    pass
                favorites.set_fav(p.relative_to(out.resolve()).as_posix(), False)
                print(i18n.tr("[-] Borrado desde la Biblioteca: {name}", name=p.name))
            else:
                return web.json_response({"ok": False, "msg": i18n.tr("Acción desconocida.")})
        except OSError as exc:
            return web.json_response({"ok": False, "msg": i18n.tr("No se pudo: {exc}", exc=exc)})
        return web.json_response({"ok": True})

    _PLAT_TAG = {"chaturbate": "Chaturbate", "stripchat": "Stripchat", "amateurtv": "AmateurTV", "camsoda": "CamSoda"}
    _preview_sem = asyncio.Semaphore(2)

    async def _durations_for(videos, ffmpeg: str, tmp: Path) -> dict:
        cache_file = tmp / ".library_durations.json"
        sem = asyncio.Semaphore(6)

        async def one(v):
            async with sem:
                return await asyncio.to_thread(library.video_duration, v, ffmpeg, cache_file)

        res = dict(zip((v.path for v in videos), await asyncio.gather(*(one(v) for v in videos))))
        if await asyncio.to_thread(library.duration_cache_dirty):
            await asyncio.to_thread(library.save_duration_cache, cache_file)
        return res

    async def library_stats(request: web.Request) -> web.Response:
        """Ficha por modelo (todas, o solo `model=plataforma::usuario`)."""
        out, tmp, ffmpeg = _lib_dirs()
        want = request.query.get("model", "").strip().lower()
        if want:
            plat, _, user = want.partition("::")
            want = f"{plat}::{user.lstrip('_')}"
        videos = await asyncio.to_thread(library.list_videos, out)
        if want:
            videos = [v for v in videos if v.model == want]
        durations = await _durations_for(videos, ffmpeg, tmp)
        stats = library.model_stats(videos, durations)
        # Metadatos por modelo en una sola pasada (antes se recorría toda la lista por cada modelo).
        meta: dict[str, dict[str, str]] = {}
        for v in videos:
            info = meta.setdefault(v.model, {"shown": "", "name": ""})
            if not info["shown"] and v.username:
                info["shown"] = str(v.username)
            if not info["name"]:
                plat0, _, _ = v.model.partition("::")
                tag0 = _PLAT_TAG.get(plat0, plat0.capitalize())
                marker = f"-{tag0}-"
                if marker in v.path.name:
                    info["name"] = v.path.name.split(marker)[0]
        models = []
        for key, st in stats.items():
            plat, _, user = key.partition("::")
            tag = _PLAT_TAG.get(plat, plat.capitalize())
            info = meta.get(key, {})
            models.append({
                "key": key,
                "user": info.get("shown") or info.get("name") or user,
                "platform": tag,
                "count": st["count"],
                "bytes": st["bytes"],
                "size": _fmt_size(st["bytes"]),
                "seconds": round(st["seconds"]),
                "duration": _format_duration(st["seconds"]),
                "avg": _format_duration(st["seconds"] / st["count"]) if st["count"] else "-",
                "first": time.strftime("%d/%m/%Y", time.localtime(st["first"])),
                "last": time.strftime("%d/%m/%Y %H:%M", time.localtime(st["last"])),
                "last_epoch": st["last"],
                "hours": [round(x) for x in st["hours"]],
                "weekdays": [round(x) for x in st["weekdays"]],
            })
        models.sort(key=lambda m: m["seconds"], reverse=True)
        return web.json_response({
            "models": models,
            "total_seconds": round(sum(m["seconds"] for m in models)),
            "total_duration": _format_duration(sum(m["seconds"] for m in models)),
            "total_size": _fmt_size(sum(m["bytes"] for m in models)),
            "total_count": sum(m["count"] for m in models),
        })

    async def library_preview(request: web.Request) -> web.Response:
        out, tmp, ffmpeg = _lib_dirs()
        v = library.resolve_library_video(out, request.query.get("p", ""))
        if v is None:
            raise web.HTTPNotFound()
        thumbs_dir = tmp / ".libthumbs"
        strip = await asyncio.to_thread(library.preview_path, v, thumbs_dir)
        if not await asyncio.to_thread(_cached_file_nonempty, strip):
            d = await asyncio.to_thread(library.video_duration, v, ffmpeg, tmp / ".library_durations.json")
            async with _preview_sem:
                strip = await asyncio.to_thread(library.make_preview, v, ffmpeg, thumbs_dir, d)
        if strip is None or not await asyncio.to_thread(strip.exists):
            raise web.HTTPNotFound()
        return web.Response(body=await asyncio.to_thread(strip.read_bytes), content_type="image/jpeg",
                            headers={"Cache-Control": "max-age=86400"})

    async def library_trim(request: web.Request) -> web.Response:
        """Guarda el tramo [start, end] (segundos) como vídeo nuevo, sin recodificar."""
        from core.postprocess import SESSION_RE, format_session_time
        out, tmp, ffmpeg = _lib_dirs()
        try:
            body = await request.json()
            start, end = float(body.get("start")), float(body.get("end"))
        except Exception:
            return web.json_response({"ok": False, "msg": i18n.tr("Faltan el inicio y el fin del recorte.")})
        v = library.resolve_library_video(out, str(body.get("p", "")))
        if v is None:
            return web.json_response({"ok": False, "msg": i18n.tr("Ese vídeo ya no existe o no es de la app.")})
        p = v.path
        start = max(0.0, start)
        if end - start < 1:
            return web.json_response({"ok": False, "msg": i18n.tr("El recorte tiene que durar al menos 1 segundo.")})
        m = SESSION_RE.match(p.stem)
        new_start = v.start + start
        if m:
            # El recorte lleva la hora real de su inicio, así aparece bien ordenado en la Biblioteca
            new_ts = format_session_time(new_start, p.stem)
            rest = p.stem[m.end():].replace("-recorte", "")
            rest = re.sub(r"-\d+$", "", rest)
            base = f"{m.group('user')}-{m.group('plat')}-{new_ts}{rest}-recorte"
        else:
            from datetime import datetime, timedelta, timezone
            st = config_mgr.data["settings"]
            tz = timezone(timedelta(hours=float(st.get("timezone_offset_hours", 1))))
            plat_key, _, user_key = v.model.partition("::")
            fname = config_mgr.format_filename(
                v.username or user_key, v.platform or plat_key,
                datetime.fromtimestamp(new_start, tz))
            base = Path(fname).stem
        dest = p.with_name(base + ".mp4")
        n = 2
        while dest.exists():
            dest = p.with_name(f"{base}-{n}.mp4")
            n += 1
        part = dest.with_name(dest.stem + ".tmp.mp4")
        cmd = [ffmpeg, "-y", "-v", "error", "-ss", f"{start:.3f}", "-i", str(p), "-t", f"{end - start:.3f}",
               "-map", "0", "-c", "copy", "-avoid_negative_ts", "make_zero", "-movflags", "+faststart", str(part)]

        def run():
            return subprocess.run(cmd, capture_output=True, text=True, timeout=900)

        try:
            res = await asyncio.to_thread(run)
            if res.returncode != 0 or not part.exists() or part.stat().st_size == 0:
                part.unlink(missing_ok=True)
                err = (res.stderr or "").strip().splitlines()
                return web.json_response({"ok": False, "msg": i18n.tr("ffmpeg no pudo recortar: {err}", err=err[-1] if err else i18n.tr("error desconocido"))})
            part.replace(dest)
            try:
                filenames.register_output(
                    out, dest, model=v.model, start=new_start,
                    username=v.username, platform=v.platform, kind="trim",
                )
            except OSError:
                pass
        except Exception as exc:
            part.unlink(missing_ok=True)
            return web.json_response({"ok": False, "msg": i18n.tr("No se pudo recortar: {exc}", exc=exc)})
        print(i18n.tr("[+] Recorte guardado: {name} ({dur})", name=dest.name, dur=_format_duration(end - start)))
        return web.json_response({"ok": True, "msg": i18n.tr("Recorte guardado ({dur}).", dur=_format_duration(end - start)),
                                  "p": dest.relative_to(out).as_posix(), "name": dest.name})

    async def cleanup_preview(request: web.Request) -> web.Response:
        def f(name: str) -> float:
            try:
                return max(0.0, float(request.query.get(name, "0").replace(",", ".")))
            except ValueError:
                return 0.0
        plan = await asyncio.to_thread(
            library.cleanup_plan,
            Path(config_mgr.data["paths"]["output_dir"]),
            Path(config_mgr.data["paths"]["temp_dir"]),
            f("days"), f("gb"),
        )
        total = sum(v.size for v, _ in plan)
        return web.json_response({
            "count": len(plan),
            "gb": round(total / 1024 ** 3, 1),
            "examples": [f"{v.path.name} ({r})" for v, r in sorted(plan, key=lambda x: x[0].start)[:6]],
        })

    async def save_settings(request: web.Request) -> web.Response:
        form = await request.post()
        msg, warnings = apply_settings_mapping(config_mgr, form)
        raise web.HTTPFound(f"/?tab=settings&msg_type={'warn' if warnings else 'ok'}&msg=" + quote(msg))

    async def app_show(request: web.Request) -> web.Response:
        try:
            import main as _main
            fn = _main.RUNTIME.get("show_window")
            if callable(fn):
                fn()
        except Exception:
            pass
        return web.Response(text="ok")

    # ---- comprimir la biblioteca (recodificar vídeos viejos para ocupar menos) ----
    compressor = LibraryCompressor(config_mgr)

    async def library_compress_status(request: web.Request) -> web.Response:
        return web.json_response(compressor.status())

    async def library_compress_start(request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except Exception:
            body = {}
        if not isinstance(body, dict):
            body = {}
        raw_ps = body.get("ps")
        ps = [str(x) for x in raw_ps] if isinstance(raw_ps, list) else None

        def num(name: str, default: float) -> float:
            try:
                return max(0.0, float(body.get(name, default)))
            except (TypeError, ValueError):
                return default

        res = await compressor.start(
            ps=ps, codec=str(body.get("codec") or ""),
            older_than_days=num("older_than_days", 0), min_mb=num("min_mb", 50),
            cq=int(num("cq", 0)),
        )
        return web.json_response(res)

    async def library_compress_stop(request: web.Request) -> web.Response:
        return web.json_response(compressor.stop())

    async def _compress_cleanup(_app) -> None:
        await compressor.close()

    app = web.Application()
    app.on_cleanup.append(_compress_cleanup)
    app.router.add_get("/", index)
    app.router.add_post("/app/show", app_show)
    app.router.add_post("/model/pause", model_pause)
    app.router.add_post("/model/notify", model_notify)
    app.router.add_post("/model/remove", model_remove)
    app.router.add_post("/settings", save_settings)
    app.router.add_get("/cleanup/preview", cleanup_preview)
    app.router.add_post("/notify/test", notify_test)
    app.router.add_get("/library/list", library_list)
    app.router.add_get("/library/thumb", library_thumb)
    app.router.add_get("/library/frame", library_frame)
    app.router.add_post("/library/action", library_action)
    app.router.add_get("/library/video", library_video)
    app.router.add_get("/library/stats", library_stats)
    app.router.add_get("/library/items", library_items)
    app.router.add_post("/library/favorite", library_favorite)
    app.router.add_post("/library/watched", library_watched)
    app.router.add_get("/library/tags", library_tags)
    app.router.add_post("/library/tags", library_tags)
    app.router.add_get("/library/playlists", library_playlists)
    app.router.add_post("/library/playlist", library_playlist)
    app.router.add_get("/library/junk", library_junk)
    app.router.add_post("/library/junk", library_junk)
    app.router.add_get("/library/preview", library_preview)
    app.router.add_post("/library/trim", library_trim)
    app.router.add_get("/library/compress", library_compress_status)
    app.router.add_post("/library/compress", library_compress_start)
    app.router.add_post("/library/compress/stop", library_compress_stop)
    app.router.add_post("/recover-temp", recover_temp_handler)
    app.router.add_get("/thumb/{session_name}", get_thumb)
    app.router.add_post("/add", add_model)
    app.router.add_post("/recording/start", recording_start)
    app.router.add_post("/recording/stop", recording_stop)
    from api import register_api  # API JSON + eventos para la app nueva (Tauri)
    register_api(app, config_mgr, session_mgr, render_queue, post=post)
    return app


def busy_model_keys(session_mgr, render_queue, temp_root: Path) -> set[str]:
    """Modelos con algo pendiente (grabando/cola/render/temporal reciente), normalizados."""
    from core.postprocess import parse_session_name, clean_model_key

    busy = {clean_model_key(k) for k, t in session_mgr.active_sessions.items() if not t.done()}
    names = [str(e[1]) for e in list(getattr(render_queue, "_queue", []))
             if isinstance(e, (tuple, list)) and len(e) >= 2]
    names += list(getattr(session_mgr, "render_progress", {}).keys())
    for name in names:
        parsed = parse_session_name(name)
        if parsed:
            busy.add(parsed[0])
    try:
        if temp_root.exists():
            now = time.time()
            for d in temp_root.iterdir():
                v = d / "video"
                if d.is_dir() and v.exists() and now - v.stat().st_mtime < 600:
                    parsed = parse_session_name(d.name)
                    if parsed:
                        busy.add(parsed[0])
    except OSError:
        pass
    return busy


def pending_merge_candidates(
    candidates_file: Path,
    *,
    busy_models: set[str],
    gap_minutes: float,
    now: float | None = None,
    check_exists: bool = True,
) -> list[dict]:
    """Vídeos renderizados que aún esperan poder unirse con otro trozo.

    Solo devuelve candidatos existentes cuyo modelo sigue ocupado o cuyo margen de
    unión todavía no venció. Cada elemento incluye `remaining` (segundos que quedan
    de margen, o None si el modelo sigue ocupado) y los datos para mostrarlo en la UI.
    """
    try:
        items = json.loads(candidates_file.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(items, list):
        return []
    gap = max(0.0, float(gap_minutes)) * 60
    ref = time.time() if now is None else float(now)
    out: list[dict] = []
    for c in items:
        if not isinstance(c, dict):
            continue
        path = c.get("path")
        if not path:
            continue
        if check_exists and not Path(path).exists():
            continue
        model = str(c.get("model") or "")
        end = float(c.get("start") or 0.0) + float(c.get("duration") or 0.0)
        busy = model in busy_models
        if busy or (gap > 0 and ref - end < gap):
            remaining = None if busy else max(0.0, end + gap - ref)
            out.append({
                "path": str(path),
                "session": str(c.get("session") or Path(str(path)).stem),
                "model": model,
                "username": str(c.get("username") or ""),
                "platform": str(c.get("platform") or ""),
                "remaining": remaining,
            })
    return out


def count_pending_merge_candidates(
    candidates_file: Path,
    *,
    busy_models: set[str],
    gap_minutes: float,
    now: float | None = None,
    check_exists: bool = True,
) -> int:
    """Cuenta vídeos renderizados que aún esperan poder unirse con otro trozo."""
    return len(pending_merge_candidates(
        candidates_file, busy_models=busy_models, gap_minutes=gap_minutes, now=now,
        check_exists=check_exists))


def _merge_info_html(config_mgr: ConfigManager) -> str:
    st = config_mgr.data["settings"]
    gap = float(st.get("merge_gap_minutes", 10))
    min_s = float(st.get("min_recording_seconds", 0))
    cand = Path(config_mgr.data["paths"]["temp_dir"]) / ".render_candidates.json"
    n = count_pending_merge_candidates(cand, busy_models=set(), gap_minutes=gap)
    parts = []
    if gap > 0:
        parts.append(i18n.tr("Une cortes separados menos de {gap} min", gap=f"{gap:g}"))
    else:
        parts.append(i18n.tr("Unir cortes: desactivado"))
    if min_s > 0:
        parts.append(i18n.tr("descarta vídeos de menos de {min} s", min=f"{min_s:g}"))
    else:
        parts.append(i18n.tr("no descarta vídeos cortos"))
    pend = ""
    if n:
        pend = " · " + i18n.tr("{n} vídeo(s) renderizado(s) esperando a ver si llega otro trozo", n=n)
    tail = i18n.tr("Se cambia en")
    settings_label = i18n.tr("Ajustes")
    return (f'<p class="muted" style="margin: 0 0 10px 0;">{escape(", ".join(parts))}'
            f'{escape(pend)}. {escape(tail)} <b>{escape(settings_label)}</b>.</p>')


def _render_rec_control(session_mgr: SessionManager, total_models: int) -> str:
    enabled = bool(getattr(session_mgr, "recording_enabled", True))
    active = session_mgr.active_count() if hasattr(session_mgr, "active_count") else 0
    if enabled:
        sub = i18n.tr("Comprobando {n} canal(es) · {active} grabando ahora",
                      n=total_models, active=active)
        stop_confirm = i18n.tr("¿Detener la vigilancia? Las grabaciones en curso se cerrarán y pasarán a renderizar.")
        return (
            '<div class="card rec-control on">'
            f'  <div><div class="rec-state"><span class="rec-dot"></span>{escape(i18n.tr("Vigilancia y grabación activas"))}</div>'
            f'  <div class="rec-sub">{escape(sub)}</div></div>'
            '  <form method="post" action="/recording/stop" style="margin:0;" '
            f'data-confirm="{escape(stop_confirm)}" onsubmit="return confirm(this.dataset.confirm);">'
            f'    <button type="submit" class="btn-stop">{escape(i18n.tr("Detener vigilancia y grabación"))}</button>'
            "  </form>"
            "</div>"
        )
    closing = i18n.tr(" · {n} grabación(es) cerrándose", n=active) if active else ""
    sub = i18n.tr("No se comprueba ningún canal. El renderizado sigue funcionando") + closing + "."
    return (
        '<div class="card rec-control off">'
        f'  <div><div class="rec-state"><span class="rec-dot"></span>{escape(i18n.tr("Vigilancia y grabación detenidas"))}</div>'
        f'  <div class="rec-sub">{escape(sub)}</div></div>'
        '  <form method="post" action="/recording/start" style="margin:0;">'
        f'    <button type="submit" class="btn-start">{escape(i18n.tr("Iniciar vigilancia y grabación"))}</button>'
        "  </form>"
        "</div>"
    )


async def start_web_server(
    config_mgr: ConfigManager,
    session_mgr: SessionManager,
    render_queue: asyncio.Queue,
    host: str = "127.0.0.1",
    port: int = 8080,
    post: Any | None = None,
) -> web.AppRunner:
    app = create_web_app(config_mgr, session_mgr, render_queue, post=post)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host=host, port=port)
    await site.start()
    return runner
