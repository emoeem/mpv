# RESOURCE-INVENTORY.md: 资源清单与引用审计

> 生成: 2026-11-18 Phase 0。本报告只记录事实与候选建议, 不执行任何删除/迁移 (删除需用户授权)。

## 一、总量

| 目录 | 文件数 | 实际大小 | 引用状态 |
|---|---:|---:|---|
| shaders/ | 444 | 54.9 MiB | 36 顶层条目中 11 个被引用 (30.6%) |
| script-assets/ | 675 | 65.2 MiB | startup-format-logos 运行时动态引用 |
| fonts/ | 11 | 212.1 MiB | MFGA 4 字重生效; LXGW 双字重已弃用仍保留 |
| icc/ | 4 | 2.5 KiB | 全部被 mpv.conf 引用 |
| archive/ | 252 | 114.1 MiB | 存档区 (README.md 明确定位"不再使用的配置文件存档保留") |
| vs/ | 15 | 14 KiB | 插帧 .vpy 模板 |

## 二、shaders/ 引用明细

被引用 (11 个顶层条目, 引用位置为 mpv.conf / profiles.conf / script-opts/*.conf / scripts/*.lua / script-modules/*.lua 静态扫描):

- igv/: KrigBilateral, SSimSuperRes, SSimDownscaler, FSRCNNX_x1_16-0-4-1, FSRCNNX_x2_8-0-4-1, FSRCNNX_x2_16-0-4-1, adaptive-sharpen(.luma)
- nnedi3/ (5 个), ravu/ (ravu-zoom-ar-r3, ravu-lite-ar-r3)
- Anime4K/glsl/ 12 个, Ani4k/ 3 个, CuNNy/ 18 个 (含 dp4a/ 7 个), AnimeJaNai/ 1 个, ambient/ 1 个
- other/: nlmeans_luma, PixelClipper, colorlevels, JointBilateral
- Lua 侧: hdr-toys/ (目录级), mpv360.glsl

未被引用 (25 个顶层条目): AA, AMD, Ani, Adaptive_sharpen(顶层散件), Canvas, CfL, DPID, Deband, EDI, ETC, FSRCNNX(目录级冗余), LUT, NV, QCOM, SSim, USM, WarpSharp, color, dehaasn, deint, eq, guided, mirror, plane, igv 其余文件。

**授权文件覆盖**: 仅 Anime4K/ (LICENSE+README) 与 hdr-toys/ (LICENSE) 两处有授权说明, 其余 34 个条目无 (来源多为社区 GLSL 散件)。

注意: 动态拼接路径 (content-adaptive.lua 按内容类型选 shader) 无法 100% 静态判定, 未引用名单仅代表静态 grep 结论, 不得据此直接删除。

## 三、fonts/ 与 icc/

| 文件 | 大小 | 状态 |
|---|---:|---|
| fonts/MFGA/200|300|400|700.ttf | 共 125 MiB | gitignore, deploy.py 从用户字体目录复制, 授权未定不入库 |
| fonts/LXGWWenKaiScreen.ttf | 24.5 MiB | UI-FONTS.md 标注 2026-10-04 弃用, 保留未删 |
| fonts/LXGWZhenKaiGB-Regular.ttf | 16.7 MiB | 同上 |
| fonts/NotoSansCJK-Bold.ttc / NotoSerifCJK-Bold.ttc | 45.1 MiB | OSD/字幕通用, 无单独来源说明 |
| fonts/Material-Design-Iconic-Font.ttf / MaterialIconsRound-Regular.otf / uosc_textures.ttf | 525 KiB | 脚本/uosc 图标, 无单独来源说明 |
| icc/ITU-RBT709ReferenceDisplay.icc 等 4 个 | 2.5 KiB | mpv.conf:354 引用 |

## 四、archive/ 结构 (114.1 MiB)

| 条目 | 文件 | 大小 | 判断 |
|---|---:|---:|---|
| unused-shaders-20260927/ | 163 | 108.5 MiB | 弃用 shader 库 (RAISR 61.6M, AiUpscale 18.7M, ACNet 10.1M, ArtCNN 6.9M, ESRGAN 5.5M, CuNNy 旧版 4.8M, Pixel-art 1.0M) |
| 2026-11-13-file-browser-pre-update.tar.gz | 1 | 3.8 MiB | 更新前快照 (有明确恢复用途) |
| scripts/ | 32 | 710 KiB | 旧版/停用 Lua 脚本 |
| branding-fix-20260918-165546/ 等 4 个备份目录 | 30 | 约 1 MiB | 操作前 .bak, 有明确恢复用途 |
| script-opts/ | 21 | 39 KiB | 停用插件 opts |
| script-modules/scroll-list.lua | 1 | 8 KiB | 已由 script-modules/ 现行版本替代 |
| README.md / select.conf-orphaned-20261028 | 2 | <1 KiB | 说明 + 孤儿配置 |

处置建议 (均需用户授权后另行执行): unused-shaders-20260927 可迁出为独立备份仓或压缩包; scripts/ 与 script-opts/ 中已由现行版本完全替代且 git 历史可恢复的条目可提议删除; 有恢复用途的快照 (file-browser-pre-update, audit-backups, mfga-20261004) 建议保留。

## 五、script-assets/

| 子目录 | 文件 | 大小 | 引用 |
|---|---:|---:|---|
| startup-format-logos | 673 | 64.0 MiB | startup-format-logos.lua 动态按文件格式选 logo (仓库最大单项资产) |
| idle-branding | 1 | 1.0 MiB | idle-branding-image.lua |
| i18n | 1 | 139 KiB | yaozhi-i18n 模块 |

## 六、后续治理动作 (Phase 9 持续门禁, 本次不执行)

1. 建立 machine-readable 清单 (resource_path/upstream/license/referenced_by/sha256/size) 的脚本: 归 Phase 1 CI 的 license-audit 检查做基础版 (新增文件必须有来源记录)。
2. shaders/ 未引用条目迁移: 需用户逐目录授权。
3. fonts/ LXGW 弃用字重删除: 需用户授权。
4. 上游管控目录 (manager.json mode=check 的 8 个) 不做任何资源变更。
