"""
TrueType字体转3D模型生成器
功能：将任意TrueType字体中的字符转换为带孔洞结构的3D模型(STL格式)
核心依赖：fontTools, shapely, trimesh
"""
# ==================== 导入库 ====================
from fontTools.ttLib import TTFont  # 字体文件解析
from fontTools.pens.basePen import BasePen  # 字形轮廓采集
from shapely.geometry import Polygon  # 多边形几何处理
import trimesh  # 3D网格生成
import os  # 文件路径处理
import numpy as np
# ==================== 数据结构定义 ====================
"""
ContourPoint: 2D坐标点，tuple[float, float]
RawContour: 原始轮廓数据，list[ContourPoint]
ProcessedPolygon: 处理后的多边形结构 {
    "polygon": shapely.Polygon,
    "is_outer": bool,   # 是否外轮廓
    "children": list    # 嵌套子轮廓
}
"""
# ==================== 自定义异常 ====================
class FontProcessingError(Exception):
    """字体处理专用异常"""

    def __init__(self, message):
        super().__init__(f"字体处理错误: {message}")


# ==================== 轮廓采集笔 ====================
class ContourPen(BasePen):
    """
    字体轮廓采集工具（继承自BasePen）
    属性:
    - contours: list[RawContour] 采集到的所有轮廓
    - current_contour: RawContour 当前绘制中的轮廓
    方法:
    - _moveTo: 开始新轮廓
    - _lineTo: 绘制直线
    - _curveToOne: 处理贝塞尔曲线（简化实现）
    - _closePath: 闭合当前轮廓
    """

    def __init__(self, glyphSet):
        super().__init__(glyphSet)
        self.contours = []
        self.current_contour = []

    def _moveTo(self, pt):
        """开始新轮廓路径
        Args:
            pt (ContourPoint): 路径起点 (x, y)
        """
        self.current_contour = [pt]

    def _lineTo(self, pt):
        """绘制直线到指定点
        Args:
            pt (ContourPoint): 直线终点 (x, y)
        """
        self.current_contour.append(pt)

    def cubic_bezier(self,t, P0, P1, P2, P3):
        """计算三次贝塞尔曲线上的点"""
        x = (1 - t) ** 3 * P0[0] + 3 * (1 - t) ** 2 * t * P1[0] + 3 * (1 - t) * t ** 2 * P2[0] + t ** 3 * P3[0]
        y = (1 - t) ** 3 * P0[1] + 3 * (1 - t) ** 2 * t * P1[1] + 3 * (1 - t) * t ** 2 * P2[1] + t ** 3 * P3[1]
        return (x,y)

    def _curveToOne(self, pt1, pt2, pt3):
        """处理三次贝塞尔曲线
        Args:
            pt1: 控制点1
            pt2: 控制点2
            pt3: 曲线终点
        """
        #print(self.current_contour)
        p0=self.current_contour[-1]
        t_values = np.linspace(0, 1, 100)
        curve_points = [self.cubic_bezier(t, p0, pt1, pt2, pt3) for t in t_values]
        self.current_contour.extend(curve_points)

    def _closePath(self):
        """闭合当前轮廓路径"""
        if len(self.current_contour) > 0:
            self.contours.append(self.current_contour)
            self.current_contour = []


# ==================== 核心功能函数 ====================
def get_glyph_contours(font_path, glyph_name):
    """
    获取字形的轮廓数据

    Args:
        font_path (str): 字体文件路径
        glyph_name (str): 字形名称（如'uni4E2D'）

    Returns:
        list[RawContour]: 轮廓数据列表

    Raises:
        FileNotFoundError: 字体文件不存在
        FontProcessingError: 轮廓采集失败
    """
    if not os.path.exists(font_path):
        raise FileNotFoundError(f"字体文件不存在: {font_path}")

    try:
        font = TTFont(font_path)
        glyph_set = font.getGlyphSet()
        glyph = glyph_set[glyph_name]

        pen = ContourPen(glyph_set)
        glyph.draw(pen)
        #print("pen.contours",pen.contours)
        """返回的pen.contours结构是两层的多边形点(x,y)的列表，
        一个多边形就是一个闭合的列表，多个多边形形成一个两层列表
        如：[[...],[,,,],[,,,]...]
        """
        return pen.contours
    except KeyError:
        raise FontProcessingError(f"缺失字形: {glyph_name}")
    except Exception as e:
        raise FontProcessingError(f"轮廓采集失败: {str(e)}")


def build_contour_hierarchy(contours):
    """
    构建带孔洞的层级结构
    Args:
        contours (list[RawContour]): 原始轮廓数据

    Returns:
        list[ProcessedPolygon]: 层级结构数据

    实现步骤：
    1. 转换轮廓为Shapely多边形
    2. 通过面积符号判断内外轮廓
    3. 构建轮廓层级树
    """
    processed = []

    # 转换原始数据为多边形
    for contour in contours:
        coords = [(x, y) for x, y in contour]
        if len(coords) < 3:
            continue  # 跳过无效轮廓

        # 计算有符号面积（判断轮廓方向）
        area = 0.5 * sum(x * y1 - x1 * y
                         for (x, y), (x1, y1) in zip(coords, coords[1:] + coords[:1]))
        is_outer = area < 0  # 外轮廓为顺时针

        # 创建多边形并修复几何
        poly = Polygon(coords).buffer(0)
        processed.append({
            "polygon": poly,
            "is_outer": is_outer,
            "children": []
        })
    """processed多边形列表是一个字典的数据结构，由三部分组成"""
    # 按面积降序排序（外层优先）
    processed.sort(key=lambda x: x["polygon"].area, reverse=True)

    # 构建层级结构
    hierarchy = []
    """先加入外轮廓到hierarchy，从小到大排序"""
    for poly in processed:
        if poly["is_outer"]:
            hierarchy.insert(0,poly)
    """再从大到小排序的多边形列表中，找到大的内轮廓
    再到hierarchy找到它的直接的父外轮廓，并加入到其父外轮廓的孩子列表中"""
    for poly in processed:
        if not poly["is_outer"]:
            # 寻找父级外轮廓
            for parent in hierarchy:
                if parent["polygon"].contains(poly["polygon"]):
                    parent["children"].append(poly)
                    break

    """完成后的层表列表的每一项为一个外轮廓包含的内轮廓，
    是一个字典，由三部分组成：多边表，外轮廓标记，内轮廓列表
            [
            {'polygon': <POLYGON ((106 76,  ...>, 
             'is_outer': True, 
             'children': [{'polygon': <POLYGON ((145 91,...>, 'is_outer': False}]}, 
            {'polygon': <POLYGON ((66 35, ...>, 
             'is_outer': True, 
             'children': [{'polygon': <POLYGON ((57 148, ...>, 'is_outer': False}]}
            ]
            """
    return hierarchy


def extrude_contours(hierarchy, height=10.0):
    """
    挤出3D网格
    Args:
        hierarchy (list[ProcessedPolygon]): 层级结构数据
        height (float): 挤出高度

    Returns:
        trimesh.Trimesh: 合并后的3D网格

    实现细节：
    - 处理带孔洞的多边形
    - 自动几何修复
    - 网格合并
    """
    #层次结构为两层结构：外轮廓以及其的直接内轮廓

    meshes = []

    for outer in hierarchy:
        #if not outer["is_outer"]:
        #    continue
        """对每一个外轮廓，如果其有直接内轮廓，则形成一个带也洞的多边形
        否则，直接生成一个实心的多边形"""
        # 处理孔洞
        if outer["children"]:
            holes = [child["polygon"].exterior.coords[:-1] for child in outer["children"]]
            shape = Polygon(outer["polygon"].exterior, holes=holes).buffer(0)
        else:
            shape = outer["polygon"]
        """将生成的多边形通过挤出，建立一个3D mesh"""
        # 生成3D网格
        mesh = trimesh.creation.extrude_polygon(shape, height=height)
        """extrude_polygon(polygon, height, **kwargs)
           polygon: 输入的多边形对象，需为二维坐标点序列‌
           height: 挤出高度值（可为正负值，对应不同方向）‌
           kwargs 包含扩展参数：
             transform: 挤出过程中的变换矩阵‌
             cap: 是否封闭挤出端面（默认 True）
             section: 自定义挤出截面形状‌"""
        meshes.append(mesh)   #多个mesh的列表

    combined = trimesh.util.concatenate(meshes)
    combined.merge_vertices()
    combined.remove_unreferenced_vertices()
    return combined
    """trimesh.util.concatenate 是用于将多个meshes列表的Trimesh对象合并为单一网格的工具函数"""

# ==================== 主生成函数 ====================
def generate_stl_from_string(font_path, text, output_file, height=10.0, spacing=2.0):
    """
    生成字符串的3D模型
   Args:
        font_path (str): 字体文件路径
        text (str): 输入文本
        output_file (str): 输出STL文件路径
        height (float): 模型高度（毫米）
        spacing (float): 字符间距（字体单位）

    Raises:
        ValueError: 无效输入参数
        FontProcessingError: 生成过程失败
    """
    # 参数验证
    if not text or not isinstance(text, str):
        raise ValueError("输入文本无效")
    if not font_path.lower().endswith(('.ttf', '.otf')):
        raise ValueError("仅支持TTF/OTF字体")

    try:
        font = TTFont(font_path)
        cmap = font.getBestCmap()  # 获取字符编码映射表
    except Exception as e:
        raise FontProcessingError(f"字体加载失败: {str(e)}")

    all_meshes = []   #所有字的3D mesh
    x_offset = 0.0  # X轴偏移量

    # 处理每个字符
    for char in text:
        code_point = ord(char)
        glyph_name = cmap.get(code_point, f"uni{code_point:04X}")

        try:
            # 第一步获取轮廓数据
            contours = get_glyph_contours(font_path, glyph_name)
            if not contours:
                print(f"跳过空白字符: {char}")
                continue

            # 构建层级结构
            hierarchy = build_contour_hierarchy(contours)

            # 生成一个字符的3D网格
            char_mesh = extrude_contours(hierarchy, height)

            # 计算字符宽度
            bounds = char_mesh.bounds

            char_width = abs(bounds[1][0] - bounds[0][0])

            # 应用位置偏移
            char_mesh.apply_translation([x_offset, 0, 0])

            all_meshes.append(char_mesh)

            # 更新偏移量
            x_offset += char_width + spacing
        except Exception as e:
            print(f"生成字符'{char}'失败: {str(e)}")
            continue

    # 导出最终模型
    if not all_meshes:
        raise FontProcessingError("未生成有效模型")

    final_mesh = trimesh.util.concatenate(all_meshes)
    final_mesh.merge_vertices()
    final_mesh.remove_unreferenced_vertices()
    final_mesh.export(output_file)
    print("\n生成结果统计：")
    print(f"顶点数量：{len(final_mesh.vertices)}")
    print(f"三角面片：{len(final_mesh.faces)}")
    print(f"模型尺寸：{final_mesh.extents}")
    print(f"成功生成模型: {output_file}")



# ==================== 使用示例 ====================
if __name__ == "__main__":
    # 生成"中"字的3D模型
    generate_stl_from_string(
        font_path="simkai.ttf",
        text="徐雨明",
        output_file="chinese_char.stl",
        height=25.0,
        spacing=10.0
    )
