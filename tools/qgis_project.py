"""用 QGIS Python 运行，生成使用相对路径的独立课设工程。"""
import os
from pathlib import Path
from qgis.core import (QgsApplication,QgsProject,QgsVectorLayer,QgsCoordinateReferenceSystem,
 QgsFillSymbol,QgsLineSymbol,QgsMarkerSymbol,QgsCategorizedSymbolRenderer,QgsRendererCategory,
 QgsSingleSymbolRenderer,QgsTextFormat,QgsTextBufferSettings,QgsPalLayerSettings,
 QgsVectorLayerSimpleLabeling,QgsMapSettings,QgsMapRendererParallelJob,Qgis)
from qgis.PyQt.QtGui import QColor,QFont,QFontDatabase
from qgis.PyQt.QtCore import QSize

QgsApplication.setPrefixPath(os.environ['QGIS_PREFIX_PATH'],True)
app=QgsApplication([],False)
app.initQgis()
QFontDatabase.addApplicationFont("C:/Windows/Fonts/msyh.ttc")
folder=Path(__file__).resolve().parents[1]/'GIS'
package=(folder/'Kaifeng.gpkg').as_posix()
file=(folder/'汴安_开封古城.qgz').as_posix()
pr=QgsProject.instance()
pr.setFileName(file)
pr.setFilePathStorage(Qgis.FilePathType.Relative)
pr.setCrs(QgsCoordinateReferenceSystem("EPSG:32650"))
pr.setTitle('汴安　开封古城片区教学推演　© OpenStreetMap contributors ODbL')
def area(c,b,w=.25):
 return QgsFillSymbol.createSimple(dict(color=c,outline_color=b,outline_width=str(w)))
def line(c,w,dash=False):
 return QgsLineSymbol.createSimple(dict(line_color=c,line_width=str(w),line_style='dash' if dash else 'solid',capstyle='round',joinstyle='round'))
def marker(c,w):
 return QgsMarkerSymbol.createSimple(dict(name='circle',color=c,outline_color='white',outline_width='0.45',size=str(w)))
def add(name,title,symbol,show=True,key=None,label=None,color='#243c57',size=8):
 lyr=QgsVectorLayer(package+'|layername='+name,title,'ogr')
 assert lyr.isValid() and lyr.crs().authid()=='EPSG:32650',name
 if key:lyr.setRenderer(QgsCategorizedSymbolRenderer(key,[QgsRendererCategory(k,v,k) for k,v in symbol.items()]))
 else:lyr.setRenderer(QgsSingleSymbolRenderer(symbol))
 if label:
  f=QgsTextFormat();f.setFont(QFont("Microsoft YaHei"));f.setSize(size);f.setColor(QColor(color))
  buf=QgsTextBufferSettings();buf.setEnabled(True);buf.setSize(.7);buf.setColor(QColor('#ffffff'));f.setBuffer(buf)
  lab=QgsPalLayerSettings();lab.fieldName=label;lab.isExpression=label!='name';lab.setFormat(f)
  if lyr.geometryType()==Qgis.GeometryType.Line:lab.placement=Qgis.LabelPlacement.Line
  elif lyr.geometryType()==Qgis.GeometryType.Polygon:lab.placement=Qgis.LabelPlacement.Horizontal
  else:lab.placement=Qgis.LabelPlacement.AroundPoint;lab.dist=3
  lyr.setLabeling(QgsVectorLayerSimpleLabeling(lab));lyr.setLabelsEnabled(True)
 pr.addMapLayer(lyr);pr.layerTreeRoot().findLayer(lyr.id()).setItemVisibilityChecked(show)
 return lyr
extent=add('study_area','研究范围（自定义）',area('#f1f4f6','#6688ad',.5)).extent()
add('water','常年水面',area('#9bd7ef','#75b4d5'),label='name',color='#236d9c',size=9)
add('road','步行路网（最大连通分量）',line('#bdcad6',.38))
add('road_node','路网节点',marker('#7f86ac',1.6),False)
add('population_sim','模拟人口格心',marker('#ab78c9',1.6),False)
add('poi','地名与设施',marker('#456180',2.6),False,label='name')
add('flood_all_sim','全部情景积水面（请先筛选时刻）',area('#f8b163','#ec7f32'),False)
add('flood_s2_t90','强降雨 90 分钟　模拟积水',{'高':area('#efa3a3','#da4745'),'中':area('#fcc788','#ef8b2d'),'低':area('#ffe295','#e3ac26')},key='risk',label="\"name\" || ' ' || \"depth_cm\" || ' cm'",size=9)
add('site_sim','模拟积水点',marker('#cb4e37',2.3),False)
add('closed_s2_t90','强降雨 90 分钟　禁行边',line('#d95b44',.72),False)
add('route_demo','常规和绕行对照',{'常规':line('#b9433a',1.1,True),'绕行':line('#145be5',1.35)},key='name')
add('shelter_s2_t90','模拟避险点（非官方）',{'可用':marker('#009e84',4.2),'暂停开放':marker('#8395ab',4.2)},key='state',label='name',size=8)
extent.scale(1.12)
settings=QgsMapSettings();settings.setDestinationCrs(pr.crs());settings.setLayers([a.layer() for a in pr.layerTreeRoot().findLayers() if a.isVisible()]);settings.setOutputSize(QSize(1050,950));settings.setExtent(extent)
from qgis.core import QgsReferencedRectangle
pr.viewSettings().setDefaultViewExtent(QgsReferencedRectangle(extent,pr.crs()))
assert pr.write(file)
pr.clear()
import re, zipfile
with zipfile.ZipFile(file) as z:
 parts={n:z.read(n) for n in z.namelist()}
with zipfile.ZipFile(file,'w',compression=zipfile.ZIP_DEFLATED) as z:
 for n,content in parts.items():
  if n.endswith('.qgs'):
   content=re.sub(rb' saveUser(Full)?="[^"]*"',b'',content)
   content=re.sub(rb'<author>[^<]*</author>',b'<author>Kaifeng GIS</author>',content)
  z.writestr(n,content)
assert pr.read(file) and len(pr.mapLayers())==12 and all(l.isValid() for l in pr.mapLayers().values())
settings.setLayers([a.layer() for a in pr.layerTreeRoot().findLayers() if a.isVisible()])
job=QgsMapRendererParallelJob(settings);job.start();job.waitForFinished()
dst=folder.parent/'.work'
dst.mkdir(exist_ok=True)
job.renderedImage().save(str(dst/'qgis.png'))
print('QGIS read-back OK',len(pr.mapLayers()),'layers')
pr.clear()
del job
app.exitQgis()
