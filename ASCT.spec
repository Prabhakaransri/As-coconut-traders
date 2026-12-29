"""Build four Windows entry points with one runtime directory."""
from pathlib import Path
from PIL import Image, ImageDraw
from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs


def role_icon(role):
    # Simple white pictograms distinguish the desktop shortcuts at small icon sizes.
    color = {'Sales': '#1957D7', 'Stock': '#08785C', 'Owner': '#6330BB', 'AllInOne': '#D95B0E'}[role]
    icon = Image.new('RGBA', (256, 256))
    draw = ImageDraw.Draw(icon)
    draw.rounded_rectangle((6, 6, 249, 249), radius=60, fill=color)
    white = '#FFFFFF'
    if role == 'AllInOne':
        for x in (48, 138):
            for y in (48, 138):
                draw.rounded_rectangle((x, y, x + 70, y + 70), radius=13, fill=white)
    elif role == 'Sales':
        draw.polygon([(64, 47), (192, 47), (192, 207), (171, 191), (149, 207),
                      (128, 191), (107, 207), (85, 191), (64, 207)], fill=white)
        for y, width in [(78, 54), (111, 88), (144, 88)]:
            draw.rounded_rectangle((84, y, 84 + width, y + 13), radius=4, fill=color)
    elif role == 'Stock':
        draw.polygon([(47, 83), (128, 41), (209, 83), (209, 174), (128, 217), (47, 174)], fill=white)
        draw.line([(41, 82), (128, 127), (215, 82)], fill=color, width=13, joint='curve')
        draw.line([(128, 127), (128, 219)], fill=color, width=13)
        draw.line([(86, 60), (168, 103), (168, 138)], fill=color, width=13, joint='curve')
    else:
        for x, y in [(50, 143), (109, 108), (168, 68)]:
            draw.rounded_rectangle((x, y, x + 38, 201), radius=6, fill=white)
        draw.line([(50, 109), (108, 66), (143, 67), (174, 42)], fill=white, width=13, joint='curve')
    name = Path(workpath) / f'ASCT_{role}.ico'
    icon.save(name, sizes=[(n, n) for n in (16, 20, 24, 32, 40, 48, 64, 128, 256)])
    return str(name)


billing = 'AS_Coconut_Traders_Billing.py'
owner = 'launch_owner.py'
data, binaries, imports = collect_all('reportlab')
data += [('AS_Coconut_Traders_Logo.png', '.'), ('AS_Coconut_Traders_Header_Logo.png', '.'),
         ('Coconut_Banner.png', '.'), ('fonts', 'fonts')]
binaries += collect_dynamic_libs('freetype')
analysis = Analysis([billing, owner], binaries=binaries, datas=data, hiddenimports=imports)
archive = PYZ(analysis.pure)


def entry_point(role, source):
    # Retain every PyInstaller startup hook and run only the selected application script.
    other = owner if source == billing else billing
    scripts = [row for row in analysis.scripts if Path(row[1]).name != other]
    assert len(scripts) == len(analysis.scripts) - 1
    assert Path(scripts[-1][1]).name == source
    return EXE(archive, scripts, [], name='ASCT_' + role, exclude_binaries=True,
               icon=role_icon(role), manifest='ASCT.manifest', console=False, upx=False)


sales = entry_point('Sales', billing)
stock = entry_point('Stock', billing)
dashboard = entry_point('Owner', owner)
combined = entry_point('AllInOne', billing)
bundle = COLLECT(combined, sales, stock, dashboard, analysis.binaries, analysis.datas,
                 name='AS_Coconut_Traders_Billing', upx=False)
