-- sub-fastwhisper: 使用 whisper-cli 生成字幕
-- 按 Ctrl+w 为当前视频生成 srt 字幕（input.conf ALT+f 同一入口）
--
-- 2026-11-18 审阅重写：os.execute 字符串拼接改为 subprocess argv 数组
-- （路径含空格/引号时旧写法会断裂，也避免命令注入面）；模型路径与识别语言
-- 改为 script-opts 可配置（旧版硬编码 large-v3-turbo + zh）。

local mp = require 'mp'
local msg = require 'mp.msg'
local opts = require 'mp.options'

local o = {
    whisper_bin = 'whisper-cli',
    model_path = '/usr/share/whisper.cpp-model-large-v3-turbo/ggml-large-v3-turbo.bin',
    language = 'zh',
}
opts.read_options(o, 'sub_fastwhisper')

local function generate_subtitles()
    local path = mp.get_property("path")
    if not path or path == "" then
        mp.osd_message("无视频文件", 2)
        return
    end

    if path:match("^https?://") then
        mp.osd_message("在线视频不支持", 2)
        return
    end

    local base = path:match("^(.*)%.[^%.]+$") or path
    local srt_path = base .. ".srt"

    local f = io.open(srt_path, "r")
    if f then
        f:close()
        mp.osd_message("加载已有字幕", 1)
        mp.commandv("sub_add", srt_path)
        return
    end

    local audio_file = "/tmp/voicefox_whisper_" .. mp.get_property("pid") .. ".wav"
    mp.osd_message("正在提取音频...", 0)

    local extract = mp.command_native({
        name = "subprocess", playback_only = false,
        capture_stdout = true, capture_stderr = true,
        args = { "ffmpeg", "-y", "-i", path, "-vn",
                 "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1", audio_file },
    })
    if not (type(extract) == "table" and tonumber(extract.status) == 0) then
        mp.osd_message("音频提取失败", 2)
        msg.warn("ffmpeg 音频提取失败，详见终端")
        return
    end

    mp.osd_message("正在语音识别...", 0)

    local whisper = mp.command_native({
        name = "subprocess", playback_only = false,
        capture_stdout = true, capture_stderr = true,
        args = { o.whisper_bin, "-m", o.model_path, "-l", o.language,
                 "-f", audio_file, "-osrt", "-of", base },
    })

    os.remove(audio_file)

    if not (type(whisper) == "table" and tonumber(whisper.status) == 0) then
        msg.warn("whisper-cli 退出码非 0（模型路径/识别参数见 script-opts/sub_fastwhisper.conf）")
    end

    local f2 = io.open(srt_path, "r")
    if f2 then
        f2:close()
        mp.osd_message("字幕已生成", 1)
        mp.commandv("sub_add", srt_path)
    else
        mp.osd_message("字幕生成失败", 2)
    end
end

mp.add_key_binding("Ctrl+w", "fastwhisper-gen", generate_subtitles)
-- input.conf 的 ALT+f「生成 AI 字幕」入口
mp.register_script_message("sub-fastwhisper", generate_subtitles)
