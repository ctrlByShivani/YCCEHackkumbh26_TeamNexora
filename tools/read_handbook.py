from pathlib import Path
import fitz
root=Path(__file__).resolve().parents[1]
source=Path(r'C:\Users\bhada\OneDrive\Desktop\Anuwad AI\hackkumbh-2026-participant-handbook.pdf')
doc=fitz.open(source)
text=[]
for i,page in enumerate(doc):
    content=page.get_text()
    text.append(f'\n--- PAGE {i+1} ---\n'+content)
    if 'ED-02' in content or 'Sub-Second' in content or 'Sub-second' in content:
        page.get_pixmap(matrix=fitz.Matrix(1.5,1.5)).save(str(root/f'tools/cache/handbook-page-{i+1}.png'))
(root/'tools/cache/handbook.txt').write_text('\n'.join(text),encoding='utf8')
print('Pages:',len(doc))
for i,t in enumerate(text):
    if 'ED-02' in t or 'Sub-Second' in t or 'Sub-second' in t:
        print(t)
