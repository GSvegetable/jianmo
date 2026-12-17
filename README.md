# jianmo

山田凉 3D 展示页 —— Three.js 真三维场景，程序化建模。

## 目录

| 路径 | 说明 |
|---|---|
| `index.html` | 展示页 |
| `app.js` / `app.bundle.js` | 场景源码 / esbuild 打包产物（经典脚本，可直接 `file://` 打开） |
| `model.js` | 模型数据（量化分块，约 4.8 MB） |
| `tools/build_model.py` | 建模脚本：SDF 平滑布尔 + surface nets 等值面提取 |
| `frames-png/` | 早期版本的 36 张序列帧（保留作素材，页面不再使用） |
| `package.json` | three + esbuild |

## 建模

`tools/build_model.py` 用有符号距离场（SDF）描述角色：约 40 个图元（椭球、圆台、圆角盒），
用平滑并集 / 平滑差集融合成**连续曲面**，再做 surface nets 等值面提取：

- 全身 3.5 mm 体素 → 14.3 万顶点 / 28.7 万三角面
- 五官单独 1.5 mm 体素，贴在脸部曲面上
- 法线取 SDF 梯度，颜色取最近图元的材质
- 位置量化到 uint16、法线 int8、索引按 y 分块用 uint16

重新生成模型：`npm run model`；打包脚本：`npm run build`。

## 交互

拖拽任意角度旋转、滚轮缩放（OrbitControls），双击回正，「自动旋转」36°/s。
