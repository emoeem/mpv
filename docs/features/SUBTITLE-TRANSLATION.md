# AI 字幕翻译功能说明

> 更新: 2026-11-18。实现: `scripts/sub-translate.lua` (mpv 控制层) + `subtitle-translation/` (Python 执行层, 纯标准库)。

## 1. 功能入口

| 入口 | 说明 |
|---|---|
| `CTRL+ALT+n` | 翻译当前选中的外挂字幕; 任务进行中再按一次取消 |
| input.conf 菜单 | 字幕 > 在线字幕 > AI 翻译当前字幕 |
| deploy.py 探测 | `subtitle_translation` 项: available / degraded (缺密钥) / unavailable (引擎缺失) |

## 2. 安全边界 (路线图 8.3)

- API 密钥三选一: 环境变量 > `files/subtitle-translation/credentials.txt` (第一行, files/ 已 gitignore) > CLI 参数 (不推荐)。**script-opts 里永远没有密钥。**
- 测试断言密钥值不出现在任何 stdout/stderr; deploy.py 只检查凭据存在性, 不读取值。
- 每次翻译前 OSD 明示 Provider 与目标语言 (字幕内容会发送给所选 API 端点, 用户知情可控)。
- 翻译任务异步于播放 (`playback_only=false`), 失败/断网不影响播放。

## 3. 字幕保护 (路线图 8.4)

- 时间戳、序号、事件顺序、[Script Info]、[V4+ Styles]、Comment 行逐字保留。
- `{\...}` 覆盖标签与 `\N`/`\n` 硬换行以占位符保护, 译文精确还原; 模型弄丢的标签按原序追加回行尾, 不丢弃。
- 绘图事件 (`{\p1}...{\p0}`) 与空行/纯标签行不进入翻译队列。
- 结构异常的 Dialogue 行原样保留, 不翻译也不破坏。
- 输出为 `<名字>.<目标语言>.<后缀>` 新文件; 原字幕逐字节不变; 输出已存在需显式覆盖确认。
- 编码: utf-8(-sig) / utf-16 / latin-1 自动识别; CRLF/LF 与 BOM 按原样保留。

## 4. 批处理 / 缓存 / 校验 (路线图 8.5)

- 分批: 每批 ≤60 cue 且 ≤3000 字符 (conf 可调); 单条超长独立成批; 批间携带前后文各 1 条 (仅上下文, 不要求返回)。
- 校验: 响应必须 JSON 数组、id 与请求精确对齐 (禁止按顺序对齐)、重复/缺失/多余 id 均判失败。
- 重试: 429/5xx/超时指数退避 (默认 3 次); 401/404 等不重试。
- 缓存: SQLite 逐 cue, 键 = provider|model|源语言|目标语言|prompt 版本|受保护原文; 重复任务零 API 请求 (有测试)。
- 取消: SIGTERM/再按一次键 → exit 130, 已完成部分留在缓存, 不写半成品输出文件。

## 5. UI 与状态 (路线图 8.6/8.7)

- 任务状态 `user-data/sub-translate` {running, done, total, output, error}。
- 进行中按 conf 的 `status_interval` 轮询 `cache/subtitle-translation/status.json` 显示 OSD 进度。
- 完成 OSD 给出输出路径; 不自动替换当前主/次字幕 (用户用 `sub_add` 或文件菜单手动加载, 避免覆盖用户选择)。
- 与现有链路分工: sub-assrt/sub-wyzie (搜索下载) / sub-fastwhisper (生成) / autosubsync (对轴) / ALT+m (导出内封) 保持原职责, 翻译只消费外挂字幕文件。

## 6. 已验证项与未验证项

已验证 (Mock Provider 端到端, `tests/python/test_subtitle_translation.py` 36 项):
成功流/缓存零重复请求/401 不重试/429 重试恢复/5xx 耗尽/无效 JSON/缺 cue/重复 cue/超时/
SIGTERM 取消无输出/输出已存在需 force/无密钥报错/损坏输入报错/Unicode/取消后缓存可复用。

未验证: 真实 Provider 端点连通性 (需用户自己的 API Key); 宿主 mpv 内 CTRL+ALT+n 全链路
(引擎与脚本已过语法与加载冒烟, 真实翻译待用户配好密钥后按 §7 复验)。

## 7. 真实端点复验步骤 (手动)

```bash
# 1. 放密钥
mkdir -p files/subtitle-translation && echo "sk-..." > files/subtitle-translation/credentials.txt
# 2. 状态确认
python3 deploy.py --check     # subtitle_translation 应转 [可用]
# 3. 命令行冒烟 (任一外挂字幕)
python3 subtitle-translation/cli.py translate --input test.srt --lang zh-Hans \
    --base-url <你的端点> --model <你的模型> --api-key-file files/subtitle-translation/credentials.txt
# 4. 播放器内: 挂载外挂字幕 → CTRL+ALT+n → 观察 OSD 进度与完成提示
```
