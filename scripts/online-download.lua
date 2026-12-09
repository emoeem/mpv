-- online-download.lua - yt-dlp 下载任务管理 (路线图 Phase 6)
--
-- 与在线播放分离的下载流程: CTRL+ALT+w 抓取当前播放 URL (非网络文件时读剪贴板),
-- 经 spool 信箱目录交给 online-media/download_manager.py 顺序执行。
--
-- 通信: cache/online-download/spool/{task-*.json, cancel-*, status.json}
-- 状态: user-data/online-download {running, done, failed, active, percent}
-- 消息: download <url> 程序化加任务 / cancel-all 取消全部 / status OSD 状态
--
-- 安全: URL 仅 http/https 且 <2KB (Python 侧二次校验); argv 数组; 凭据路径
-- 不进日志。输出目录/格式见 script-opts/online_download.conf。

local mp = require 'mp'
local msg = require 'mp.msg'
local utils = require 'mp.utils'
local opts = require 'mp.options'

local o = {
    output_dir = '~/Downloads',      -- 绝对路径或 ~ 展开
    format = 'bv*+ba/b',
    max_concurrent = 1,              -- 1-2
    cookies_file = '',               -- 绝对路径; 文件内容不进仓库/日志
    archive_file = '',               -- 可选 --download-archive 落点
    allow_playlist = 'no',
    ytdl = 'yt-dlp',
    status_interval = 2,             -- 任务进行中 OSD 轮询秒数, 0 关闭
}
opts.read_options(o, 'online_download')

local IS_WINDOWS = mp.get_property('platform') == 'windows'
    or (package.config or ''):sub(1, 1) == '\\'
local PYTHON = IS_WINDOWS and 'python' or 'python3'

local manager_request_id = nil    -- command_native_async 句柄
local manager_running = false
local last_summary = ''

-- uosc 探测: 脚本按字母序先于 uosc 加载, uosc 的 uosc-version 广播到达时监听器
-- 尚未注册, 载入时快照必然误报; 改为点击时同步查询已加载脚本列表 (始终准确)。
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


local spool_dir = mp.command_native({'expand-path', '~~/cache/online-download/spool'})
local status_file = spool_dir .. '/status.json'
local history_file = mp.command_native({'expand-path', '~~/cache/online-download/history.jsonl'})

local function publish(state)
    mp.set_property_native('user-data/online-download', state)
end

local function osd(message, duration)
    mp.osd_message(message, duration or 2)
end

-- ---------------- spool 写入 ----------------

-- PowerShell 单引号字面量: 只需把 ' 写成 '' (与 rife.lua 同款)
local function ps_quote(value)
    return "'" .. tostring(value):gsub("'", "''") .. "'"
end

local function ensure_spool()
    if IS_WINDOWS then
        mp.command_native({name='subprocess', playback_only=false, capture_stdout=true,
            args={'powershell', '-NoProfile', '-Command',
                'New-Item -ItemType Directory -Force -LiteralPath ' .. ps_quote(spool_dir) .. ' | Out-Null'}})
    else
        mp.command_native({name='subprocess', playback_only=false, capture_stdout=true,
            args={'mkdir', '-p', spool_dir}})
    end
end

local task_seq = 0
local function write_task(url, format_override)
    ensure_spool()
    -- os.time 秒级粒度在快速连点时会撞 id (同 id 文件互相覆盖), 加微秒+序号
    task_seq = task_seq + 1
    local task_id = string.format('%d%04d%02d', os.time(),
        math.floor((mp.get_time() % 1) * 10000), task_seq % 100)
    local task = {
        url = url,
        output_dir = mp.command_native({'expand-path', o.output_dir}),
        format = format_override or o.format,
        cookies_file = o.cookies_file ~= '' and mp.command_native({'expand-path', o.cookies_file}) or '',
        archive = o.archive_file ~= '' and mp.command_native({'expand-path', o.archive_file}) or '',
        no_playlist = o.allow_playlist ~= 'yes',
    }
    local path = spool_dir .. '/task-' .. task_id .. '.json'
    local f = io.open(path, 'w')
    if not f then
        osd('下载任务写入失败: ' .. path, 3)
        return nil
    end
    f:write(utils.format_json(task))
    f:close()
    return task_id
end

-- ---------------- 管理器进程 ----------------

local function manager_exit()
    manager_running = false
    manager_request_id = nil
    publish({running = false})
end

local function start_manager()
    if manager_running then return end
    ensure_spool()
    local script = mp.command_native({'expand-path', '~~/online-media/download_manager.py'})
    local argv = {
        PYTHON, script, 'run',
        '--spool', spool_dir,
        '--ytdl', o.ytdl,
        '--max-concurrent', tostring(math.max(1, math.min(2, tonumber(o.max_concurrent) or 1))),
        '--history', history_file,
        '--mpv-pid', tostring(mp.get_property('pid') or ''),
    }
    manager_running = true
    publish({running = true})
    manager_request_id = mp.command_native_async({
        name = 'subprocess',
        playback_only = false,     -- 退出播放不杀下载
        capture_stdout = true,
        capture_stderr = true,
        args = argv,
    }, function() manager_exit() end)
end

-- ---------------- URL 采集 ----------------

local function read_clipboard()
    local candidates
    if IS_WINDOWS then
        candidates = {{'powershell', '-NoProfile', '-Command', 'Get-Clipboard'}}
    else
        candidates = {{'wl-paste', '--no-newline'}, {'xclip', '-selection', 'clipboard', '-o'},
            {'pbpaste'}}
    end
    for _, argv in ipairs(candidates) do
        local result = mp.command_native({
            name = 'subprocess', playback_only = false,
            capture_stdout = true, capture_stderr = true, args = argv,
        })
        if type(result) == 'table' and tonumber(result.status) == 0
            and result.stdout and result.stdout ~= '' then
            return result.stdout
        end
    end
    return nil
end

local function sanitize_url(raw)
    local url = tostring(raw or ''):gsub('^%s+', ''):gsub('%s+$', '')
    if url == '' or #url > 2048 then return nil end
    if not url:match('^https?://[%w%.%-]+') then return nil end
    return url
end

local function submit_url(raw, quiet, format_override, source_label)
    local url = sanitize_url(raw)
    if not url then
        if not quiet then osd('无效 URL（仅支持 http/https）', 3) end
        return nil
    end
    local task_id = write_task(url, format_override)
    if task_id then
        start_manager()
        if not quiet then
            local domain = url:match('^https?://([^/]+)') or '?'
            local label = source_label and ('来源: ' .. source_label .. ' · ') or ''
            osd(('下载任务已加入队列 (%s%s)\n画质: %s → %s')
                :format(label, domain, format_override or o.format, o.output_dir), 3.5)
        end
    end
    return task_id
end

local function get_current_media_url()
    -- 下载当前流的 URL 决策: 优先用 online-media 发布的原始页面 URL
    -- (B 站等签名 CDN 直链无法直接喂 yt-dlp, 必须交给它重新解析页面);
    -- 非在线播放时退回当前 path, 再退回剪贴板。
    if mp.get_property_bool('user-data/online-media/matched', false) then
        for _, key in ipairs({'source-url', 'canonical-url'}) do
            local raw = mp.get_property('user-data/online-media/' .. key)
            local url = sanitize_url(raw)
            if url then return url, '页面链接' end
        end
    end
    local path = mp.get_property('path') or ''
    local url = sanitize_url(path)
    if url then return url, '当前流' end
    url = sanitize_url(read_clipboard())
    if url then return url, '剪贴板' end
    return nil, nil
end

local function collect_url()
    local url, source = get_current_media_url()
    if not url then
        osd('没有可下载的 URL: 当前非网络流, 剪贴板也没有有效链接', 3)
        return
    end
    submit_url(url, false, nil, source)
end

-- ---------------- 状态轮询 ----------------

local function read_status()
    local f = io.open(status_file, 'r')
    if not f then return nil end
    local content = f:read('*a')
    f:close()
    local ok, data = pcall(utils.parse_json, content)
    if not ok or type(data) ~= 'table' then return nil end
    return data
end

local function summarize(data)
    local active, done, failed, percent = 0, 0, 0, nil
    for _, t in ipairs(data.tasks or {}) do
        if t.status == 'running' then
            active = active + 1
            if type(t.percent) == 'number' then percent = math.floor(t.percent) end
        elseif t.status == 'done' then
            done = done + 1
        elseif t.status == 'failed' or t.status == 'invalid' then
            failed = failed + 1
        end
    end
    return active, done, failed, percent
end

if o.status_interval and tonumber(o.status_interval) > 0 then
    mp.add_periodic_timer(tonumber(o.status_interval), function()
        if not manager_running then return end
        local data = read_status()
        if not data then return end
        local active, done, failed, percent = summarize(data)
        local summary = ('下载: 进行中 %d · 完成 %d · 失败 %d%s')
            :format(active, done, failed, percent and (' (' .. percent .. '%)') or ' (进度未知)')
        if summary ~= last_summary then
            last_summary = summary
            osd(summary, 1.5)
            publish({running = true, active = active, done = done, failed = failed,
                     percent = percent})
        end
    end)
end

-- ---------------- uosc 任务面板 ----------------

local STATUS_LABEL = {
    queued = '排队中', running = '下载中', done = '完成',
    failed = '失败', canceled = '已取消', duplicate = '重复跳过', invalid = '无效',
}

local function task_hint(t)
    local label = STATUS_LABEL[t.status] or t.status
    if t.status == 'running' then
        label = label .. (type(t.percent) == 'number'
            and (' ' .. math.floor(t.percent) .. '%') or ' (进度未知)')
    elseif t.status == 'failed' or t.status == 'invalid' then
        label = label .. ': ' .. tostring(t.error or '')
    elseif t.status == 'done' and (t.filepath or '') ~= '' then
        label = label .. ': ' .. tostring(t.filepath)
    end
    return label
end

local function open_folder()
    local dir = mp.command_native({'expand-path', o.output_dir})
    local argv
    if IS_WINDOWS then
        argv = {'explorer', dir}
    elseif mp.get_property('platform') == 'darwin' then
        argv = {'open', dir}
    else
        argv = {'xdg-open', dir}
    end
    mp.command_native({name='subprocess', playback_only=false, capture_stdout=false,
        capture_stderr=false, args=argv})
end

-- 画质预设: 标准 yt-dlp 格式选择串 (value 传给 download-quality)
local QUALITY_PRESETS = {
    {label = '最高画质 (视频+音频)', format = 'bv*+ba/b'},
    {label = '1080p 限制', format = 'bv*[height<=1080]+ba/b[height<=1080]'},
    {label = '720p 限制', format = 'bv*[height<=720]+ba/b[height<=720]'},
    {label = '480p 限制 (省流量)', format = 'bv*[height<=480]+ba/b[height<=480]'},
}

local function download_panel(update)
    local data = read_status()
    local url, source = get_current_media_url()
    local items = {}

    -- 第一区块: 下载当前播放的流媒体 (核心动作, 一键即下)
    local has_stream = url ~= nil
    items[#items + 1] = {
        title = '下载当前播放的流媒体',
        hint = has_stream and ('来源: ' .. (source or '?') .. ' · ' .. tostring(url):sub(1, 60))
            or '无可下载 URL (非网络流且剪贴板为空)',
        muted = not has_stream,
        selectable = has_stream,
        keep_open = true,
        value = {'script-message-to', 'online_download', 'download-current'},
    }
    items[#items + 1] = {
        title = '仅音频 (最佳音轨)',
        hint = '适合音乐/播客',
        muted = not has_stream,
        selectable = has_stream,
        keep_open = true,
        value = {'script-message-to', 'online_download', 'download-quality', 'ba/b', 'audio'},
    }
    local quality_children = {}
    for _, preset in ipairs(QUALITY_PRESETS) do
        quality_children[#quality_children + 1] = {
            title = preset.label, hint = preset.format,
            keep_open = true,
            value = {'script-message-to', 'online_download', 'download-quality', preset.format},
        }
    end
    items[#items + 1] = {
        title = '按画质下载', hint = '选一种画质限制', muted = not has_stream,
        selectable = has_stream,
        items = quality_children,
        keep_open = true,
    }
    items[#items + 1] = {title = '', selectable = false, muted = true}

    -- 第二区块: 任务队列
    local active_count = 0
    if data and type(data.tasks) == 'table' then
        for i = #data.tasks, 1, -1 do   -- 最新任务在最上
            local t = data.tasks[i]
            items[#items + 1] = {
                title = tostring(t.url or '?'),
                hint = task_hint(t),
                keep_open = true,
                value = {'script-message-to', 'online_download', 'task-click', tostring(t.id), tostring(t.status)},
            }
        end
        for _, t in ipairs(data.tasks) do
            if t.status == 'running' or t.status == 'queued' then active_count = active_count + 1 end
        end
    end
    if active_count == 0 and not data then
        items[#items + 1] = {title = '队列为空', hint = '用上方动作开始下载', selectable = false, muted = true}
    end
    items[#items + 1] = {title = '', selectable = false, muted = true}
    items[#items + 1] = {title = '全部取消', hint = '取消排队与下载中的任务',
        keep_open = true, value = {'script-message-to', 'online_download', 'cancel-all', 'menu'}}
    items[#items + 1] = {title = '打开输出目录', hint = o.output_dir,
        value = {'script-message-to', 'online_download', 'open-folder'}}
    items[#items + 1] = {title = '刷新', keep_open = true,
        value = {'script-message-to', 'online_download', 'menu'}}

    if uosc_present() then
        mp.commandv('script-message-to', 'uosc', update and 'update-menu' or 'open-menu',
            utils.format_json({
                type = 'online_download', title = active_count > 0
                    and ('下载器 · 进行中 %d'):format(active_count) or '下载器',
                items = items, search_style = 'disabled',
                footnote = '点击进行中的任务=取消 · 输出到 ' .. o.output_dir,
            }))
        return
    end
    osd('下载器需要 uosc 界面（当前不可用）', 2)
end

mp.register_script_message('task-click', function(task_id, status)
    if status == 'running' or status == 'queued' then
        ensure_spool()
        local f = io.open(spool_dir .. '/cancel-' .. task_id, 'w')
        if f then f:close() end
        osd('已请求取消任务 ' .. tostring(task_id), 1.5)
    elseif status == 'done' then
        osd('该任务已完成（详见输出目录）', 1.5)
    end
    download_panel(true)   -- 刷新面板
end)

mp.register_script_message('open-folder', open_folder)

-- ---------------- 接口 ----------------

mp.add_key_binding(nil, 'download', collect_url)   -- input.conf: CTRL+ALT+w
mp.register_script_message('download', function(url) submit_url(url) end)
-- 面板动作: 一键下载当前播放的流媒体 (页面 URL 优先) / 按画质下载
mp.register_script_message('download-current', function()
    local url, source = get_current_media_url()
    if not url then
        osd('没有可下载的 URL: 当前非网络流, 剪贴板也没有有效链接', 3)
        return
    end
    submit_url(url, false, nil, source)
    download_panel(true)
end)
mp.register_script_message('download-quality', function(format, tag)
    local url, source = get_current_media_url()
    if not url then
        osd('没有可下载的 URL: 当前非网络流, 剪贴板也没有有效链接', 3)
        return
    end
    submit_url(url, false, tostring(format or ''), source)
    download_panel(true)
end)
mp.register_script_message('download-quiet', function(url) submit_url(url, true) end)
mp.register_script_message('menu', function() download_panel(false) end)
mp.register_script_message('cancel-all', function()
    ensure_spool()
    local f = io.open(spool_dir .. '/cancel-all', 'w')
    if f then f:close() end
    osd('下载: 已请求取消全部任务', 2)
end)
mp.register_script_message('status', function()
    local data = read_status()
    if not data then
        osd('下载: 无任务记录', 2)
        return
    end
    local active, done, failed, percent = summarize(data)
    osd(('下载: 进行中 %d · 完成 %d · 失败 %d%s')
        :format(active, done, failed, percent and (' (' .. percent .. '%)') or ''), 3)
end)

-- 退出清理: 终止管理器 (正在下载的 yt-dlp 子进程一并收尾)
mp.register_event('shutdown', function()
    if manager_request_id then
        pcall(mp.abort_async_command, manager_request_id)
    end
end)

publish({running = false})
