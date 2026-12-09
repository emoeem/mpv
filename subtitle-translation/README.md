# subtitle-translation: AI 字幕翻译引擎

纯 Python 标准库 (3.9+) 的 SRT/ASS 字幕翻译执行层, 由 `scripts/sub-translate.lua` 调用。
设计遵循实施路线图 Phase 4: Provider 抽象、上下文批处理、逐 cue 缓存、ASS 标签保护、原字幕永不覆盖。

## 结构

```
providers/base.py              Provider 抽象 + 响应校验 (id 对齐, 禁止按数组顺序)
providers/openai_compatible.py OpenAI-compatible /chat/completions (429/5xx 指数退避)
core/parser.py                 SRT/ASS 解析与写回 (时间轴/序号/样式区/Comment 逐字保留)
core/ass_protector.py          {\...} 标签与 \N 硬换行占位符保护
core/chunker.py                按 cue 数 + 字符预算分批, 携带前后文
core/cache.py                  SQLite 逐 cue 缓存 (键含 provider/model/语言/prompt 版本/原文)
core/translator.py             编排: 缓存先行 → 分批 → 校验 → 还原 → 写新文件
cli.py                         mpv 调用入口 (stdout 协议: PROGRESS/RESULT/ERROR/CANCELED)
```

## 使用 (播放器内)

1. 密钥: `files/subtitle-translation/credentials.txt` 第一行 (files/ 已 gitignore)
   或环境变量 `MPV_SUBTITLE_TRANSLATION_API_KEY`。密钥不进 script-opts, 不进日志。
2. `script-opts/subtitle_translation.conf` 配置 base_url / model / 目标语言 / 分批参数。
3. 选中一条外挂字幕, 按 `CTRL+ALT+n` 启动; 再按取消。
4. 产出 `<名字>.<目标语言>.<后缀>` 新文件; 原字幕与当前字幕选择不受影响。
   输出文件已存在时要求显式 `--force`。

内嵌字幕请先用 `字幕 > 导出当前内封字幕` (ALT+m) 生成外挂文件再翻译。

## 使用 (命令行)

```bash
python3 subtitle-translation/cli.py translate \
    --input Episode.ass --lang zh-Hans \
    --base-url https://api.example.com/v1 --model gpt-4o-mini \
    --api-key-file files/subtitle-translation/credentials.txt
# stdout: PROGRESS d/t ... → RESULT <输出路径>; 失败 ERROR <原因> (exit 1); 取消 CANCELED (exit 130)
```

## 安全口径

- 密钥只经 `Authorization: Bearer` 头发送, 绝不进 URL、日志、错误消息。
- 日志对凭据零输出; 测试断言 `sk-` 前缀不出现于任何 stdout/stderr。
- 所有外部调用为 argv 数组 (mpv 侧 subprocess 同样数组传参)。
- 缓存目录 `cache/subtitle-translation/` (已 gitignore); 状态文件 `status.json` 只含进度数字。

## 测试

`tests/python/test_subtitle_translation.py`: 解析/写回/分块/响应校验单测 +
Mock HTTP 服务器端到端 (成功/401/429 重试/5xx 耗尽/无效 JSON/缺 cue/重复 cue/超时/SIGTERM 取消/
缓存零重复请求/不覆盖原文件)。运行: `python3 -m unittest discover -s tests/python -v`。

## 已知限制

- 仅 openai-compatible Provider; DeepL 等官方 API 待条款核实后按同一抽象接入。
- 嵌入式字幕需先导出; 字幕搜索结果直接翻译待与 sub-assrt/sub-wyzie 工作流打通。
- 进度粒度为批次级 (单批内无中间进度); 单批默认 ≤60 cue / 3000 字符, 可在 conf 调小。
