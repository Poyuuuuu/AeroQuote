"""DXF/PDF/image preview and Vision input rendering."""
from pathlib import Path


def render_document(path, output, *, dpi=150, line_width=.5, font='Microsoft JhengHei'):
    path=Path(path);output=Path(output)
    if not 72<=dpi<=300 or not .1<=line_width<=3:
        raise ValueError('DPI 需為 72–300，線寬需為 0.1–3')
    if path.suffix.lower()=='.dxf':
        import ezdxf
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        from matplotlib import font_manager
        from ezdxf.addons.drawing import RenderContext,Frontend,config
        from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
        from complexity import analyze_dxf
        doc=ezdxf.readfile(path);analysis=analyze_dxf(doc)
        analysis['circles']=sum(e.dxftype()=='CIRCLE' for e in doc.modelspace())
        analysis['curves']=sum(e.dxftype() in ('ARC','SPLINE','ELLIPSE') for e in doc.modelspace())
        analysis['text']='\n'.join(e.dxf.text if e.dxftype()=='TEXT' else e.plain_text() for e in doc.modelspace() if e.dxftype() in ('TEXT','MTEXT'))[:15000]
        available={f.name for f in font_manager.fontManager.ttflist}
        if font not in available: analysis['warnings'].append(f'系統未找到字型 {font}，中文顯示須人工檢查。')
        with plt.rc_context({'font.family':font}):
            fig=plt.figure(figsize=(10,8),dpi=dpi);ax=fig.add_axes([0,0,1,1])
            try:
                settings=config.Configuration(background_policy=config.BackgroundPolicy.WHITE,
                    color_policy=config.ColorPolicy.BLACK,lineweight_scaling=line_width)
                Frontend(RenderContext(doc),MatplotlibBackend(ax),config=settings).draw_layout(doc.modelspace(),finalize=True)
                fig.savefig(output,dpi=dpi,bbox_inches='tight',pad_inches=.1)
            finally: plt.close(fig)
        return analysis
    import pymupdf as fitz
    doc=fitz.open(path)
    try:
        if not len(doc): raise ValueError('沒有可讀頁面')
        page=doc[0];scale=min(dpi/72,2400/max(page.rect.width,page.rect.height))
        page.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False).save(output)
        return {'complexity':None,'warnings':[f'只渲染第 1 頁，共 {len(doc)} 頁'] if len(doc)>1 else [],'text':page.get_text()[:15000]}
    finally: doc.close()
