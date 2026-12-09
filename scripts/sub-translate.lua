-- sub-translate.lua - AI 字幕翻译 (Python 引擎封装)
--
-- 调用 subtitle-translation/cli.py 翻译当前外挂字幕, 生成 <名字>.<目标语言>.<后缀>
-- 的新文件, 不改动原字幕与当前主/次字幕选择 (路线图 Phase 4 / docs/features/SUBTITLE-TRANSLATION.md)。
--
-- 依赖: 系统 python3 (标准库即可); API 密钥放 files/subtitle-translation/credentials.txt
-- (第一行密钥, files/ 已 gitignore) 或环境变量 MPV_SUBTITLE_TRANSLATION_API_KEY。
-- 非秘密参数在 script-opts/subtitle_translation.conf。
--
-- 用法: CTRL+ALT+n 开始/取消; 任务状态写入 user-data/sub-translate 并周期性 OSD 显示。

local i18n = dofile(require("mp").command_native({"expand-path", "~~/script-modules/yaozhi-i18n.lua"}))
local mp = require 'mp'
local msg = require 'mp.msg'
local utils = require 'mp.utils'
local opts = require 'mp.options'

local o = {
    provider = "openai",
    base_url = "https://api.openai.com/v1",
    model = "gpt-4o-mini",
    target_lang = "zh-Hans",
    src_lang = "auto",
    max_cues = 60,
    char_budget = 3000,
    timeout = 60,
    retries = 3,
    json_mode = "no",      -- yes 时发 response_format=json_object (仅 OpenAI 正式端点)
    auto_mount = "yes",    -- 完成后自动把译文以「auto」方式加入字幕轨 (不覆盖当前选择)
    status_interval = 1,   -- 任务进行中 OSD 刷新秒数, 0 关闭
}
opts.read_options(o, "subtitle_translation")

local IS_WINDOWS = mp.get_property('platform') == 'windows'
    or (package.config or ''):sub(1, 1) == '\\'
local PYTHON = IS_WINDOWS and 'python' or 'python3'

-- 配置持久化 (yaozhi-persistence: 菜单里改语言/开关会写回 script-opts conf)
local persistence = dofile(mp.command_native({'expand-path', '~~/script-modules/yaozhi-persistence.lua'}))
local config_path = mp.command_native({'expand-path', '~~/script-opts/subtitle_translation.conf'})
local function persist_option(name, value)
    local ok, err = persistence.update_options(config_path, {[name] = tostring(value)})
    if not ok then msg.error('字幕翻译设置未保存: ' .. tostring(err)) end
    return ok == true
end

local task = {
    running = false,
    request_id = nil,      -- command_native_async 句柄 (用于取消)
    done = 0,
    total = 0,
    output = nil,
    error = nil,
    started_at = 0,
}

-- 文件级路径必须先于 start() 声明 (Lua upvalue 作用域)
-- 密钥文件: files/subtitle-translation/credentials.txt (files/ 已 gitignore)
local credentials_path = mp.command_native({'expand-path', '~~/files/subtitle-translation/credentials.txt'})
local status_file = mp.command_native({'expand-path', '~~/cache/subtitle-translation/status.json'})

local function publish()
    mp.set_property_native('user-data/sub-translate', {
        running = task.running,
        done = task.done,
        total = task.total,
        output = task.output,
        error = task.error,
    })
end

local function osd(message, duration)
    mp.osd_message(i18n.t(message), duration or 2)
end

local function status_osd()
    if not task.running then return end
    local elapsed = math.floor(mp.get_time() - task.started_at)
    osd(('AI 字幕翻译进行中 %d/%d (%ds)\nCTRL+ALT+n 取消')
        :format(task.done, task.total, elapsed), 1.5)
end

local function finish(success, result)
    task.running = false
    if success and type(result) == 'table' and result.status == 0 then
        local stdout = result.stdout or ''
        local result_path = stdout:match('RESULT (.+)')
        if result_path and result_path ~= '' then
            task.output = result_path
            task.error = nil
            -- 完成后自动挂载: sub-add auto = 追加为可用轨道, 不覆盖用户当前主/次字幕选择
            if o.auto_mount == "yes" then
                mp.commandv('sub-add', result_path, 'auto')
                osd('字幕翻译完成, 已加入字幕轨 (可用 j/k 切换)', 4)
            else
                osd(('字幕翻译完成: %s\n(自动挂载已关闭, 请手动加载)'):format(result_path), 4)
            end
            publish()
            return
        end
        local canceled = stdout:find('CANCELED', 1, true)
        if canceled then
            task.error = i18n.t('已取消')
            osd('AI 字幕翻译: 已取消', 2)
            publish()
            return
        end
        local err = stdout:match('ERROR (.+)')
        task.error = err or i18n.t('CLI 未返回结果')
    else
        task.error = i18n.t('翻译进程异常退出')
    end
    msg.error('sub-translate: ' .. tostring(task.error))
    osd('字幕翻译失败: ' .. task.error, 4)
    publish()
end

local function pick_subtitle_file()
    for _, track in ipairs(mp.get_property_native('track-list') or {}) do
        if track.type == 'sub' and track.selected and track.external then
            return track['external-filename'] or track.external_filename
        end
    end
    return nil
end

local function start()
    if task.running then
        -- 二次触发 = 取消
        if task.request_id then
            pcall(mp.abort_async_command, task.request_id)
        end
        return
    end

    local sub_file = pick_subtitle_file()
    if not sub_file then
        osd('未找到已选中的外挂字幕轨道。\n内嵌字幕请先用 字幕 > 导出当前字幕 生成外挂文件', 4)
        return
    end
    if not credentials_path or not utils.file_info(credentials_path) then
        osd(('缺少 API 密钥: 把密钥放第一行写入\n%s\n或设环境变量 MPV_SUBTITLE_TRANSLATION_API_KEY')
            :format(credentials_path or '(凭据路径未解析)'), 5)
        return
    end

    local script_path = mp.command_native({'expand-path', '~~/subtitle-translation/cli.py'})
    local argv = {
        PYTHON, script_path, 'translate',
        '--input', sub_file,
        '--provider', o.provider,
        '--base-url', o.base_url,
        '--model', o.model,
        '--lang', o.target_lang,
        '--src-lang', o.src_lang,
        '--max-cues', tostring(o.max_cues),
        '--char-budget', tostring(o.char_budget),
        '--timeout', tostring(o.timeout),
        '--retries', tostring(o.retries),
        '--api-key-file', credentials_path,
        '--cache-dir', mp.command_native({'expand-path', '~~/cache/subtitle-translation'}),
        '--status-file', status_file,   -- Lua 轮询进度用, 缺了这行轮询永远空转
    }
    if o.json_mode == "yes" then
        argv[#argv + 1] = '--json-mode'
    end

    task = {
        running = true, request_id = nil,
        done = 0, total = 0, output = nil, error = nil,
        started_at = mp.get_time(),
    }
    publish()
    osd(('AI 字幕翻译已启动 (%s → %s, 模型 %s)')
        :format(o.src_lang, o.target_lang, o.model), 3)

    task.request_id = mp.command_native_async({
        name = 'subprocess',
        playback_only = false,   -- 换文件/停止播放不中断翻译任务
        capture_stdout = true,
        capture_stderr = true,
        args = argv,
    }, function(success, result, err)
        if err == 'cancelled' then
            task.running = false
            task.error = i18n.t('已取消')
            osd('AI 字幕翻译: 已取消', 2)
            publish()
            return
        end
        finish(success, result)
    end)
end

-- 密钥文件定位见文件级声明 (credentials_path)

mp.add_key_binding(nil, 'translate', start)   -- input.conf: CTRL+ALT+n
mp.register_script_message('translate-current', start)

-- ---------------- uosc 菜单式交互 ----------------
-- uosc 探测: uosc 在自身载入时广播一次 uosc-version; 本脚本载入即注册监听。
-- 注意不能用 mp.get_script_names (mpv 0.41 Lua API 不存在, 实机验证)。
local uosc_available = false
mp.register_script_message('uosc-version', function() uosc_available = true end)
local function uosc_present()
    if uosc_available then return true end
    -- 广播存在载入顺序竞态 (晚于 uosc 载入的脚本收不到一次性广播); uosc 载入时
    -- 会无条件写入 dock-animation-mode (main.lua:1400), 以此做确定性判活。
    if mp.get_property_native('user-data/uosc/dock-animation-mode') ~= nil then
        uosc_available = true
        return true
    end
    return false
end


local function cancel_task()
    if task.running and task.request_id then
        pcall(mp.abort_async_command, task.request_id)
        osd('已请求取消翻译任务', 1.5)
    else
        osd('当前没有进行中的翻译任务', 1.5)
    end
end

local function open_menu(update)
    if not uosc_present() then
        start()   -- 无 uosc 时退化为直启（与 CTRL+ALT+n 同语义）
        return
    end
    local status_hint
    if task.running then
        status_hint = ('进行中 %d/%d'):format(task.done, task.total)
    elseif task.output then
        status_hint = '上次已完成: ' .. tostring(task.output)
    elseif task.error then
        status_hint = '上次失败: ' .. tostring(task.error)
    else
        status_hint = '空闲'
    end
    local has_key = credentials_path and utils.file_info(credentials_path)
    -- 目标语言子菜单 (选择持久化到 script-opts conf)
    local LANG_PRESETS = {
        {'zh-Hans', '简体中文'}, {'zh-TW', '繁體中文'}, {'en', 'English'},
        {'ja', '日本語'}, {'ko', '한국어'},
    }
    local lang_children = {}
    for _, preset in ipairs(LANG_PRESETS) do
        lang_children[#lang_children + 1] = {
            title = preset[2], hint = preset[1],
            active = o.target_lang == preset[1],
            keep_open = true,
            value = {'script-message-to', 'sub_translate', 'set-lang', preset[1]},
        }
    end
    local items = {
        {title = '开始翻译当前字幕', hint = '需已选中外挂字幕轨道',
            value = {'script-message-to', 'sub_translate', 'translate-current'}},
        {title = '取消任务', hint = status_hint, muted = not task.running,
            value = {'script-message-to', 'sub_translate', 'cancel'}},
        {title = '', selectable = false, muted = true},
        {title = '目标语言', hint = o.target_lang, items = lang_children, keep_open = true},
        {title = '完成后自动挂载字幕轨', hint = o.auto_mount == "yes" and '● 开启 (追加, 不覆盖选择)' or '○ 关闭',
            keep_open = true,
            value = {'script-message-to', 'sub_translate', 'toggle-auto-mount'}},
        {title = '', selectable = false, muted = true},
        {title = '密钥', hint = has_key and '已配置 (files/subtitle-translation/)' or '未配置: 密钥放 files/subtitle-translation/credentials.txt 第一行',
            selectable = false, muted = true},
        {title = '配置说明', hint = 'script-opts/subtitle_translation.conf', selectable = false, muted = true},
    }
    mp.commandv('script-message-to', 'uosc', update and 'update-menu' or 'open-menu',
        utils.format_json({
            type = 'sub_translate', title = 'AI 字幕翻译', items = items,
            search_style = 'disabled',
            footnote = '翻译不改动原字幕; 生成 <名字>.' .. o.target_lang .. '.<后缀> 新文件',
        }))
end

mp.register_script_message('menu', function() open_menu(false) end)
mp.register_script_message('cancel', cancel_task)
mp.register_script_message('set-lang', function(lang)
    o.target_lang = tostring(lang or o.target_lang)
    persist_option('target_lang', o.target_lang)
    osd('字幕翻译目标语言: ' .. o.target_lang, 2)
    open_menu(true)
end)
mp.register_script_message('toggle-auto-mount', function()
    o.auto_mount = o.auto_mount == "yes" and "no" or "yes"
    persist_option('auto_mount', o.auto_mount)
    osd('完成后自动挂载字幕轨: ' .. (o.auto_mount == "yes" and '开' or '关'), 2)
    open_menu(true)
end)

-- 周期性进度 OSD: 仅任务进行中轮询 CLI 落盘的进度 JSON
if o.status_interval and tonumber(o.status_interval) > 0 then
    mp.add_periodic_timer(tonumber(o.status_interval), function()
        if not task.running then return end
        local f = io.open(status_file, 'r')
        if not f then return end
        local content = f:read('*a')
        f:close()
        local done, total = content:match('"done":%s*(%d+).*"total":%s*(%d+)')
        if done and total then
            task.done = tonumber(done) or task.done
            task.total = tonumber(total) or task.total
            publish()
            status_osd()
        end
    end)
end

publish()
