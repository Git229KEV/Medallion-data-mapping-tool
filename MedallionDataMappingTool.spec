# -*- mode: python ; coding: utf-8 -*-

import os
import sys
import dis
import customtkinter

if sys.version_info[:3] == (3, 10, 0):
    def _safe_get_const_info(const_index, const_list):
        argval = const_index
        if const_list is not None and 0 <= const_index < len(const_list):
            argval = const_list[const_index]
        return argval, repr(argval)

    dis._get_const_info = _safe_get_const_info

ctk_dir = os.path.dirname(customtkinter.__file__)

a = Analysis(
    ['desktop_runner.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('config.yaml', '.'),
        ('data', 'data'),
        ('src/ui/templates', 'src/ui/templates'),
        (ctk_dir, 'customtkinter'),
    ] + ([('Mapping Tool Walkthrough (1).html', '.')] if os.path.exists('Mapping Tool Walkthrough (1).html') else []),
    hiddenimports=[
        'customtkinter',
        'darkdetect',
        'PIL',
        'openpyxl',
        'sqlparse',
        'pydantic',
        'tkinter',
        'tkinter.ttk',
        'tkinter.filedialog',
        'tkinter.messagebox',
        'httpx',
        'yaml',
        'webview',
        'src.agent.classify_agent',
        'src.agent.gold_agent',
        'src.agent.silver_agent',
        'src.agent.repair_orchestrator',
        'src.providers.azure_provider',
        'src.providers.ollama_provider',
        'src.providers.router',
        'src.ui.app',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'rich', 'cognee', 'pytest', 'pip', 'wheel', 'setuptools',
        'torch', 'scipy', 'pandas', 'pyarrow', 'lancedb', 'transformers',
        'sentence_transformers', 'tiktoken', 'onnxruntime', 'spacy', 'nltk', 'matplotlib'
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='MedallionDataMappingTool',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='MedallionDataMappingTool',
)
