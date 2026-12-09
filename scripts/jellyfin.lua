-- jellyfin.lua - Jellyfin 媒体库浏览与播放 (路线图 Phase 8)
--
-- 依赖 online-media/resolve_jellyfin.py (纯标准库) 做只读 REST 检索。
-- 安全口径 (路线图 12.1/12.8):
--   Token 经 X-Emby-Token 请求头传给 mpv (per-file options), 不进 URL/播放历史/日志;
--   Token 文件 files/jellyfin-credentials.txt (files/ 已 gitignore);
--   Direct Play 原样直出, 不发起客户端转码; 进度回报默认关闭 (conf 开启)。
--
-- 入口: CTRL+ALT+j; script-message jellyfin search <词> (供外部集成)。
-- 配置: script-opts/jellyfin.conf。

local mp = require 'mp'
local msg = require 'mp.msg'
local utils = require 'mp.utils'
local opts = require 'mp.options'

local o = {
    server_url = '',              -- 必填, 如 http://192.168.1.10:8096
    token_file = '~~/files/jellyfin-credentials.txt',
    progress_report = 'no',       -- yes 时每 30s 上报播放进度 (可关闭)
    progress_interval = 30,
    limit = 100,
    python = '',                  -- 留空自动
}
opts.read_options(o, 'jellyfin')

local IS_WINDOWS = mp.get_property('platform') == 'windows'
    or (package.config or ''):sub(1, 1) == '\\'
local PYTHON = o.python ~= '' and o.python or (IS_WINDOWS and 'python' or 'python3')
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

local token_file = mp.command_native({'expand-path', o.token_file})
local resolver = mp.command_native({'expand-path', '~~/online-media/resolve_jellyfin.py'})
local busy = false
local current_item_id = nil   -- 进度回报用

local function osd(message, duration)
    mp.osd_message(message, duration or 2)
end

local function publish(state)
    mp.set_property_native('user-data/jellyfin', state)
end

local function resolver_call(args)
    local argv = {PYTHON, resolver, args.command,
        '--url', o.server_url, '--token-file', token_file}
    for _, kv in ipairs(args.flags or {}) do argv[#argv + 1] = kv end
    local result = mp.command_native({
        name = 'subprocess', playback_only = false,
        capture_stdout = true, capture_stderr = true, args = argv,
    })
    if type(result) ~= 'table' or tonumber(result.status) ~= 0 then
        local err = type(result) == 'table' and result.stdout or ''
        err = err:match('ERROR (.+)') or '请求失败 (详见终端)'
        return nil, err
    end
    local ok, data = pcall(utils.parse_json, result.stdout or '')
    if not ok or type(data) ~= 'table' then
        return nil, '响应解析失败'
    end
    return data, nil
end

local function play_item(item, auth_header)
    current_item_id = item.id
    mp.commandv('loadfile', item.url, 'replace',
        'options=http-header-fields=' .. auth_header)
    osd(('Jellyfin 播放: %s'):format(item.name or ''), 2)
    publish({playing = item.name, server = o.server_url})
    if o.progress_report == 'yes' then
        start_progress_timer()
    end
end

local function item_to_menu_entry(item)
    local hint = item.type == 'Series' and '剧集' or
        item.type == 'MusicAlbum' and '专辑' or
        (item.year and tostring(item.year) or '')
    return {title = item.name, hint = hint,
        value = {'script-message-to', 'jellyfin', 'item', item.id}}
end

local function open_items(library_id, library_name, update)
    if busy then return end
    busy = true
    mp.add_timeout(0, function()
        local data, err = resolver_call({command = 'items',
            flags = {'--library', library_id, '--limit', tostring(tonumber(o.limit) or 100)}})
        busy = false
        if not data then
            osd('Jellyfin: ' .. tostring(err), 4)
            return
        end
        local items = {}
        for _, item in ipairs(data.items or {}) do
            if item.type == 'Series' or item.is_folder then
                items[#items + 1] = {title = item.name,
                    hint = item.year and tostring(item.year) or '文件夹',
                    value = {'script-message-to', 'jellyfin', 'series', item.id, item.name}}
            else
                items[#items + 1] = {title = item.name,
                    hint = item.year and tostring(item.year) or '',
                    value = {'script-message-to', 'jellyfin', 'item', item.id}}
            end
        end
        if #items == 0 then
            items[#items + 1] = {title = '(空)', selectable = false, muted = true}
        end
        if uosc_present() then
            mp.commandv('script-message-to', 'uosc', update and 'update-menu' or 'open-menu',
                utils.format_json({type = 'jellyfin', title = 'Jellyfin · ' .. library_name,
                    items = items, search_style = 'disabled'}))
        else
            osd('Jellyfin 浏览需要 uosc 界面', 2)
        end
    end)
end

local function open_series(series_id, series_name, update)
    if busy then return end
    busy = true
    mp.add_timeout(0, function()
        local data, err = resolver_call({command = 'episodes',
            flags = {'--series', series_id}})
        busy = false
        if not data then
            osd('Jellyfin: ' .. tostring(err), 4)
            return
        end
        local items = {}
        for _, item in ipairs(data.items or {}) do
            items[#items + 1] = {title = item.name,
                value = {'script-message-to', 'jellyfin', 'item', item.id}}
        end
        if #items == 0 then
            items[#items + 1] = {title = '(无剧集)', selectable = false, muted = true}
        end
        if uosc_present() then
            mp.commandv('script-message-to', 'uosc', update and 'update-menu' or 'open-menu',
                utils.format_json({type = 'jellyfin', title = 'Jellyfin · ' .. (series_name or ''),
                    items = items, search_style = 'disabled'}))
        end
    end)
end

local function open_item(item_id)
    if busy then return end
    busy = true
    mp.add_timeout(0, function()
        local data, err = resolver_call({command = 'stream', flags = {'--item', item_id}})
        busy = false
        if not data then
            osd('Jellyfin: ' .. tostring(err), 4)
            return
        end
        play_item(data, data.auth_header)
    end)
end

-- ---------------- 登录向导 (菜单内逐项 input.get, 自动登录并持久化) ----------------
local open_libraries, open_config_guide   -- 前向声明: 向导保存后跳转媒体库
local input_loaded, input = pcall(require, 'mp.input')
local persistence = dofile(mp.command_native({'expand-path', '~~/script-modules/yaozhi-persistence.lua'}))
local conf_path = mp.command_native({'expand-path', '~~/script-opts/jellyfin.conf'})

local function open_config_dir()
    local conf_dir = mp.command_native({'expand-path', '~~/script-opts'})
    local argv
    if IS_WINDOWS then
        argv = {'explorer', conf_dir}
    elseif mp.get_property('platform') == 'darwin' then
        argv = {'open', conf_dir}
    else
        argv = {'xdg-open', conf_dir}
    end
    mp.command_native({name = 'subprocess', playback_only = false, args = argv})
end

local function wizard_start()
    if not input_loaded then
        osd('文本输入不可用 (需 mpv 0.38+); 请手改 script-opts/jellyfin.conf', 4)
        return
    end
    local answers = {}
    local steps = {
        {key = 'url', prompt = 'Jellyfin 服务器地址 (如 http://192.168.1.10:8096):',
            default = o.server_url ~= '' and o.server_url or nil},
        {key = 'username', prompt = '用户名:'},
        {key = 'password', prompt = '密码 (明文回显, 登录后只保存令牌):'},
    }
    local index = 0
    local function next_step()
        index = index + 1
        local step = steps[index]
        if not step then
            local url = tostring(answers.url or ''):gsub('^%s+', ''):gsub('%s+$', '')
            if not url:match('^https?://') then
                osd('服务器地址无效 (需 http/https), 向导取消', 3)
                return
            end
            o.server_url = url
            busy = true
            osd('正在登录 Jellyfin…', 2)
            mp.add_timeout(0, function()
                local data, err = resolver_call({command = 'login', flags = {
                    '--username', tostring(answers.username or ''),
                    '--password', tostring(answers.password or ''),
                }})
                busy = false
                if not data then
                    osd('Jellyfin 登录失败: ' .. tostring(err), 4)
                    publish({error = err})
                    return
                end
                -- 令牌落盘 (files/ 已 gitignore); 密码不留任何持久化痕迹
                local f = io.open(token_file, 'w')
                if f then
                    f:write(tostring(data.token) .. '\n')
                    f:close()
                end
                persistence.update_options(conf_path, {server_url = url})
                osd(('Jellyfin 登录成功: %s\n服务器已保存, 再次点击按钮即可浏览'):format(data.user_name or ''), 3)
                publish({configured = true, user = data.user_name, server = url})
                open_libraries(false)
            end)
            return
        end
        mp.commandv('script-message-to', 'console', 'disable')
        input.get({
            prompt = step.prompt,
            default_text = step.default or answers[step.key] or '',
            submit = function(text)
                input.terminate()
                answers[step.key] = tostring(text or '')
                next_step()
            end,
        })
    end
    next_step()
end

open_config_guide = function(update)
    if not uosc_present() then
        osd('Jellyfin 未配置: 在 script-opts/jellyfin.conf 填 server_url', 3)
        return
    end
    local conf_dir = mp.command_native({'expand-path', '~~/script-opts'})
    mp.commandv('script-message-to', 'uosc', update and 'update-menu' or 'open-menu',
        utils.format_json({
            type = 'jellyfin_guide', title = 'Jellyfin 未配置',
            search_style = 'disabled',
            footnote = '配置完成后重新点击即可浏览',
            items = {
                {title = '添加服务器（登录向导）', hint = '逐项输入 服务器/用户名/密码, 自动登录并保存令牌',
                    value = {'script-message-to', 'jellyfin', 'wizard'}},
                {title = '', selectable = false, muted = true},
                {title = '第 1 步: 填服务器地址', hint = 'script-opts/jellyfin.conf 的 server_url',
                    selectable = false, muted = true},
                {title = '第 2 步: 放令牌', hint = 'files/jellyfin-credentials.txt 第一行 (控制台 > API 密钥)',
                    selectable = false, muted = true},
                {title = '', selectable = false, muted = true},
                {title = '打开配置目录', hint = conf_dir,
                    value = {'script-message-to', 'jellyfin', 'open-config-dir'}},
                {title = '重新检查并浏览', keep_open = true,
                    value = {'script-message-to', 'jellyfin', 'browse-start'}},
            },
        }))
end

open_libraries = function(update)
    if o.server_url == '' then
        open_config_guide(update)
        return
    end
    if busy then return end
    busy = true
    publish({browsing = true})
    mp.add_timeout(0, function()
        local data, err = resolver_call({command = 'libraries'})
        busy = false
        if not data then
            osd('Jellyfin: ' .. tostring(err), 4)
            publish({browsing = false, error = err})
            return
        end
        publish({browsing = false, count = #(data.libraries or {})})
        local items = {}
        for _, lib in ipairs(data.libraries or {}) do
            items[#items + 1] = {title = lib.name, hint = lib.type ~= '' and lib.type or nil,
                value = {'script-message-to', 'jellyfin', 'library', lib.id, lib.name}}
        end
        if #items == 0 then
            items[#items + 1] = {title = '(无媒体库)', selectable = false, muted = true}
        end
        if uosc_present() then
            mp.commandv('script-message-to', 'uosc', update and 'update-menu' or 'open-menu',
                utils.format_json({type = 'jellyfin', title = 'Jellyfin 媒体库',
                    items = items, search_style = 'disabled',
                    footnote = o.server_url}))
        else
            osd('Jellyfin 浏览需要 uosc 界面', 2)
        end
    end)
end

-- 播放进度回报 (conf progress_report=yes 时启用)
local progress_timer
function start_progress_timer()
    if progress_timer then return end
    progress_timer = mp.add_periodic_timer(math.max(10, tonumber(o.progress_interval) or 30),
        function()
            if not current_item_id then return end
            local pos = mp.get_property_number('time-pos')
            if not pos then return end
            mp.command_native_async({
                name = 'subprocess', playback_only = false,
                capture_stdout = true, capture_stderr = true,
                args = {PYTHON, resolver, 'progress', '--url', o.server_url,
                        '--token-file', token_file,
                        '--item', current_item_id, '--position', tostring(pos)},
            }, function() end)
        end)
end

mp.register_event('shutdown', function()
    if progress_timer then progress_timer:kill() end
end)

mp.register_script_message('library', function(id, name) open_items(tostring(id), tostring(name), true) end)
mp.register_script_message('series', function(id, name) open_series(tostring(id), tostring(name), true) end)
mp.register_script_message('item', function(id) open_item(tostring(id)) end)
mp.register_script_message('search', function(term)
    -- 外部集成入口: 打开搜索结果菜单
    if busy or o.server_url == '' then return end
    busy = true
    mp.add_timeout(0, function()
        local data, err = resolver_call({command = 'items',
            flags = {'--library', '', '--search', tostring(term or ''),
                     '--limit', tostring(tonumber(o.limit) or 100)}})
        busy = false
        if not data then
            osd('Jellyfin: ' .. tostring(err), 3)
            return
        end
        local items = {}
        for _, item in ipairs(data.items or {}) do
            items[#items + 1] = item_to_menu_entry(item)
        end
        if #items == 0 then
            items[#items + 1] = {title = '(无结果)', selectable = false, muted = true}
        end
        if uosc_present() then
            mp.commandv('script-message-to', 'uosc', 'open-menu', utils.format_json({
                type = 'jellyfin', title = 'Jellyfin 搜索: ' .. tostring(term or ''),
                items = items, search_style = 'disabled'}))
        end
    end)
end)

mp.register_script_message('open-config-dir', function()
    local conf_dir = mp.command_native({'expand-path', '~~/script-opts'})
    local argv
    if IS_WINDOWS then
        argv = {'explorer', conf_dir}
    elseif mp.get_property('platform') == 'darwin' then
        argv = {'open', conf_dir}
    else
        argv = {'xdg-open', conf_dir}
    end
    mp.command_native({name = 'subprocess', playback_only = false, args = argv})
end)
mp.register_script_message('browse-start', function() open_libraries(false) end)
mp.add_key_binding(nil, 'browse', function() open_libraries(false) end)  -- input.conf: CTRL+ALT+j

publish({browsing = false})
