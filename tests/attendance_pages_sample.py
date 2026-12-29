from pathlib import Path
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
pdfmetrics.registerFont(TTFont('Sample', 'C:/Windows/Fonts/msjh.ttc'))
Path('.test-runs').mkdir(exist_ok=True)
c=Canvas('.test-runs/attendance-pages-text.pdf',pagesize=(600,500))
for index in range(4):
    page=index//2
    c.grid([30,90,210,390,570] if index==1 else [30,210,390,570],[60,140,220,300,380,460])
    c.setFont('Sample',24)
    for x,v in enumerate(['姓名','8/4 簽到','8/5 簽到'] if not page else ['姓名','8/6 簽到','8/7 簽到']):
        if index==3 and x==0:
            v='名冊'
        c.drawString(110 if index==1 and x==0 else 65+180*x,410,v)
    for i,name in enumerate(['王小明','陳美玲','林小華','張小文'] if index%2==0 else ['高小新','李小蕙','林小英','田小月']):
        c.drawString(110 if index==1 else 65,330-i*80,name)
        for j in range(2):
            if i!=2*page+j:
                c.drawString(245+180*j,330-i*80,'已簽到')
    c.showPage()
c.save()
