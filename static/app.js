const MONTHS = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"];
const MONTHS_OF = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"];
const WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"];
const ZONES = ["Etc/GMT+12", "US/Samoa", "US/Hawaii", "US/Aleutian", "US/Alaska", "US/Pacific", "US/Mountain", "US/Central", "US/Michigan", "Canada/Atlantic", "Brazil/DeNoronha", "America/Godthab", "GMT", "Europe/London", "Europe/Berlin", "Europe/Moscow", "Europe/Astrakhan", "Asia/Almaty", "Asia/Omsk", "Asia/Novosibirsk", "Asia/Irkutsk", "Asia/Yakutsk", "Asia/Vladivostok", "Australia/Sydney", "Asia/Kamchatka"];
const MAX_PHOTOS = 10;      // ограничение альбома в Telegram
const CAPTION_LIMIT = 1024; // ограничение подписи к фото в Telegram

const $ = (id) => document.getElementById(id);
let timezone = "Europe/Moscow";

// Небольшой помощник для создания элементов (текст вставляется безопасно, не как HTML)
function el(tag, props = {}, ...children) {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
}

function toast(message) {
    const box = $("toast");
    box.textContent = message;
    // повторный показ поднимает уведомление поверх открытого диалога
    if (box.matches(":popover-open")) box.hidePopover();
    box.showPopover();
    clearTimeout(box.timer);
    box.timer = setTimeout(() => box.hidePopover(), 3000);
}

const guard = (fn) => async (...args) => {
    try { await fn(...args); } catch (e) { toast(e.message); }
};

// ---------- время в часовом поясе профиля ----------
function now() {
    const parts = new Intl.DateTimeFormat("en-CA", {
        timeZone: timezone, year: "numeric", month: "numeric", day: "numeric",
        hour: "numeric", minute: "numeric", hourCycle: "h23",
    }).formatToParts(new Date());
    return Object.fromEntries(parts.filter(p => p.type !== "literal").map(p => [p.type, Number(p.value)]));
}

const dayKey = (y, m, d) => y * 10000 + m * 100 + d;
const isPastDay = (y, m, d) => { const n = now(); return dayKey(y, m, d) < dayKey(n.year, n.month, n.day); };
// текущий час тоже считается прошедшим: его начало уже позади
const isPastHour = (y, m, d, h) => { const n = now(); return dayKey(y, m, d) * 100 + h <= dayKey(n.year, n.month, n.day) * 100 + n.hour; };
const daysIn = (y, m) => new Date(y, m, 0).getDate();
const pad = (n) => String(n).padStart(2, "0");

function tick() {
    const n = now();
    $("clock").textContent = `${n.day} ${MONTHS_OF[n.month - 1]}, ${pad(n.hour)}:${pad(n.minute)}`;
}

// ---------- каналы ----------
const views = new Map(); // id канала -> {open, year, month, day}
let openChannels = [];

async function renderChannels() {
    const channels = await api.getChannels();
    openChannels = channels;
    const list = $("channels");
    list.replaceChildren();
    if (!channels.length) list.append(el("p", {className: "empty"}, "Пока пусто. Добавьте первый канал кнопкой «+»."));

    for (const channel of channels) {
        if (!views.has(channel.id)) {
            const n = now();
            views.set(channel.id, {open: false, year: n.year, month: n.month, day: null});
        }
        const view = views.get(channel.id);
        const body = el("div", {className: "channel-body", hidden: !view.open});
        const avatar = channel.avatar
            ? el("img", {className: "avatar", src: channel.avatar, alt: ""})
            : el("span", {className: "avatar"}, channel.name[0].toUpperCase());
        const head = el("button", {className: "channel-head"}, avatar,
            el("span", {className: "channel-title"}, el("b", {}, channel.name), el("small", {}, channel.link)),
            el("span", {className: "chevron"}, "▾"));
        const card = el("section", {className: "channel" + (view.open ? " open" : "")}, head, body);
        head.onclick = guard(async () => {
            view.open = !view.open;
            card.classList.toggle("open", view.open);
            await toggleBody(channel, body, view);
        });
        list.append(card);
        channel.body = body;
        if (view.open) await renderCalendar(channel, body);
    }
}

// ---------- анимации ----------
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

function animate(node, frames, duration = 180) {
    if (reducedMotion.matches || !node.isConnected) return Promise.resolve();
    return node.animate(frames, {duration, easing: "ease"}).finished.catch(() => {});
}

// [как уходит старое содержимое, откуда появляется новое]
const TRANSITIONS = {
    next: ["translateX(-32px)", "translateX(32px)"],
    prev: ["translateX(32px)", "translateX(-32px)"],
    in: ["scale(1.15)", "scale(0.8)"],   // приближение из центра
    out: ["scale(0.8)", "scale(1.15)"],  // отдаление
};
const shown = {opacity: 1, transform: "none"};
const hiddenAt = (transform) => ({opacity: 0, transform});

async function toggleBody(channel, body, view) {
    const collapsed = {height: "0px", paddingTop: "0px", paddingBottom: "0px", opacity: 0};
    const full = () => {
        const style = getComputedStyle(body);
        return {height: `${body.offsetHeight}px`, paddingTop: style.paddingTop, paddingBottom: style.paddingBottom, opacity: 1};
    };
    if (view.open) {
        await renderCalendar(channel, body);
        if (!view.open) return; // успели закрыть, пока грузилось
        body.getAnimations().forEach(a => a.cancel());
        body.hidden = false;
        await animate(body, [collapsed, full()], 250);
    } else if (!body.hidden) {
        await animate(body, [full(), collapsed], 220);
        if (!view.open) body.hidden = true;
    }
}

async function renderCalendar(channel, body, transition) {
    const view = views.get(channel.id);
    const {year, month, day} = view;
    const seq = view.seq = (view.seq || 0) + 1;
    const posts = await api.getPosts(channel.id, year, month);
    if (view.seq !== seq) return; // уже переключили дальше

    const old = body.querySelector(".calendar");
    const oldHeight = old?.offsetHeight;
    if (transition && old) {
        await animate(old, [shown, hiddenAt(TRANSITIONS[transition][0])], 130);
        if (view.seq !== seq) return;
    }
    const content = el("div", {className: "calendar"});
    const show = () => {
        body.replaceChildren(content);
        if (!transition || !old) return;
        animate(content, [hiddenAt(TRANSITIONS[transition][1]), shown], 220);
        // высота меняется плавно: у месяца и часов она разная
        animate(body, [
            {height: `${body.offsetHeight - content.offsetHeight + oldHeight}px`},
            {height: `${body.offsetHeight}px`},
        ], 220);
    };

    const step = (delta) => guard(async () => {
        const date = new Date(view.year, view.month - 1 + (view.day ? 0 : delta), view.day ? view.day + delta : 1);
        view.year = date.getFullYear();
        view.month = date.getMonth() + 1;
        if (view.day) view.day = date.getDate();
        await renderCalendar(channel, body, delta > 0 ? "next" : "prev");
    });
    const title = day ? `${day} ${MONTHS_OF[month - 1]} ${year}` : `${MONTHS[month - 1]} ${year}`;
    const nav = el("div", {className: "nav"},
        el("button", {className: "icon", onclick: step(-1), ariaLabel: "Назад"}, "‹"),
        el("h3", {}, title),
        el("button", {className: "icon", onclick: step(1), ariaLabel: "Вперёд"}, "›"));
    content.append(nav);

    if (day) {
        content.append(el("button", {className: "ghost", onclick: guard(async () => { view.day = null; await renderCalendar(channel, body, "out"); })}, "← К месяцу"));
        const grid = el("div", {className: "hours"});
        fillHours(grid, posts, year, month, day, (hour, post) => openEditor(channel, {year, month, day, hour}, post));
        content.append(grid);
        show();
        return;
    }

    const counts = {};
    const failed = new Set();
    for (const post of posts) {
        counts[post.day] = (counts[post.day] || 0) + 1;
        if (post.error) failed.add(post.day);
    }

    const grid = el("div", {className: "days"});
    for (const name of WEEKDAYS) grid.append(el("span", {className: "weekday"}, name));
    const offset = (new Date(year, month - 1, 1).getDay() + 6) % 7; // неделя с понедельника
    for (let i = 0; i < offset; i++) grid.append(el("span"));

    const today = now();
    for (let d = 1; d <= daysIn(year, month); d++) {
        const past = isPastDay(year, month, d) && !failed.has(d);
        const isToday = dayKey(year, month, d) === dayKey(today.year, today.month, today.day);
        const tile = el("button", {className: "tile" + (past ? " past" : "") + (isToday ? " today" : "") + (failed.has(d) ? " failed" : "")},
            el("span", {}, String(d)));
        if (counts[d]) tile.append(el("span", {className: "badge"}, String(counts[d])));
        tile.onclick = guard(async () => {
            if (past) return toast("Невозможно выбрать прошедший день");
            view.day = d;
            await renderCalendar(channel, body, "in");
        });
        grid.append(tile);
    }
    content.append(grid);
    show();
}

function fillHours(grid, posts, year, month, day, onPick, selected) {
    grid.replaceChildren();
    for (let hour = 0; hour < 24; hour++) {
        const post = posts.find(p => p.day === day && p.hour === hour);
        const past = isPastHour(year, month, day, hour) && !post?.error;
        const tile = el("button", {type: "button", className: "tile" + (past ? " past" : "") + (hour === selected ? " selected" : "") + (post?.error ? " failed" : "")});
        if (post && post.photos[0]) tile.append(el("img", {src: post.photos[0], alt: ""}));
        else if (post) tile.classList.add("filled");
        tile.append(el("span", {className: "hour-label"}, `${pad(hour)}:00`));
        tile.onclick = () => past ? toast("Невозможно выбрать прошедший час") : onPick(hour, post);
        grid.append(tile);
    }
}

// ---------- редактор поста ----------
let draft = null; // {channel, id, year, month, day, hour, photos, text}
let monthPosts = [];

async function openEditor(channel, slot, post) {
    draft = {channel, id: post?.id, ...slot, photos: [...(post?.photos || [])], text: post?.text || ""};
    $("editorTitle").textContent = post ? "Редактирование поста" : "Новый пост";
    $("deleteButton").hidden = !post;
    $("linkInput").value = "";
    $("postText").value = draft.text;
    $("dateInput").value = `${slot.year}-${pad(slot.month)}-${pad(slot.day)}`;
    const n = now();
    $("dateInput").min = `${n.year}-${pad(n.month)}-${pad(n.day)}`;
    renderPhotos();
    updateCounter();
    await renderEditorHours();
    $("postError").textContent = post?.error ? `Не опубликован. ${post.error}. Выберите новое время или удалите пост.` : "";
    $("postError").hidden = !post?.error;
    $("editor").showModal();
}

async function renderEditorHours() {
    const current = draft;
    const posts = await api.getPosts(current.channel.id, current.year, current.month);
    if (current !== draft) return;
    monthPosts = posts;
    fillHours($("editorHours"), posts, current.year, current.month, current.day, (hour, post) => {
        if (post && post.id !== current.id) return toast("На этот час уже есть пост");
        current.hour = hour;
        renderEditorHours();
    }, current.hour);
}

function renderPhotos() {
    const box = $("photos");
    box.replaceChildren();
    draft.photos.forEach((src, i) => {
        const remove = el("button", {type: "button", className: "remove", ariaLabel: "Убрать фото"}, "×");
        remove.onclick = () => { draft.photos.splice(i, 1); renderPhotos(); updateCounter(); };
        box.append(el("figure", {}, el("img", {src, alt: `Фото ${i + 1}`}), remove));
    });
    if (draft.photos.length < MAX_PHOTOS) {
        box.append(el("button", {type: "button", className: "add-photo", onclick: () => $("fileInput").click()}, "+ фото"));
    }
    box.classList.toggle("single", draft.photos.length === 0);
}

function updateCounter() {
    const length = $("postText").value.length;
    const limit = draft.photos.length ? CAPTION_LIMIT : 4096;
    $("counter").textContent = `${length} / ${limit}`;
    $("counter").classList.toggle("over", length > limit);
}

const parse = guard(async () => {
    const url = $("linkInput").value.trim();
    if (!url) return;
    const current = draft;
    await busy($("parseButton"), async () => {
        const result = await api.parseLink(url, current.channel.id);
        if (current !== draft) return; // редактор уже закрыли или открыли другой пост
        const text = $("postText").value;
        // та же работа второй раз: картинки не дублируем, добавляем только новые теги
        const repeated = hasLink(text, result.link);
        const room = MAX_PHOTOS - current.photos.length;
        if (!repeated) current.photos.push(...result.photos.slice(0, room));
        $("postText").value = mergeCaption(text, result);
        if ($("linkInput").value.trim() === url) $("linkInput").value = "";
        if (repeated) toast("Эта ссылка уже добавлена: фото не продублированы");
        else if (result.photos.length > room) toast(`В посте может быть не больше ${MAX_PHOTOS} фото, лишние не добавлены`);
        renderPhotos();
        updateCounter();
    });
});

const schedule = guard(async () => {
    const d = draft;
    const text = $("postText").value.trim();
    if (!text && !d.photos.length) return toast("Пост пустой");
    if (text.length > (d.photos.length ? CAPTION_LIMIT : 4096)) return toast("Описание слишком длинное для Telegram");
    if (d.hour === null) return toast("Выберите час");
    if (isPastHour(d.year, d.month, d.day, d.hour)) return toast("Невозможно выбрать прошедший час");
    if (monthPosts.some(p => p.day === d.day && p.hour === d.hour && p.id !== d.id)) return toast("На этот час уже есть пост");

    await busy($("scheduleButton"), async () => {
        await api.savePost(d.channel.id, {id: d.id, year: d.year, month: d.month, day: d.day, hour: d.hour, text, photos: d.photos});
        $("editor").close();
        await renderCalendar(d.channel, d.channel.body);
        toast(`Отложено на ${d.day} ${MONTHS_OF[d.month - 1]}, ${pad(d.hour)}:00`);
    });
});

// ---------- настройки ----------
function zoneLabel(zone) {
    const offset = new Intl.DateTimeFormat("en", {timeZone: zone, timeZoneName: "shortOffset"})
        .formatToParts(new Date()).find(p => p.type === "timeZoneName").value;
    return `${offset} · ${zone.split("/").pop().replace("_", " ")}`;
}

async function loadSettings() {
    const data = await request("GET", "/get_settings");
    timezone = data.timezone || timezone;
    return data;
}

const openSettings = guard(async () => {
    const data = await loadSettings();
    $("bot-api").value = data.bot_api || "";
    $("danbooru-login").value = data.danbooru_login || "";
    $("danbooru-key").value = data.danbooru_api_key || "";
    $("display-name").value = data.display_name;
    $("time-zone").value = timezone;
    $("settingsDialog").showModal();
});

const saveSettings = guard(async (event) => {
    event.preventDefault();
    const displayName = $("display-name").value;
    await busy(event.submitter, async () => {
        await request("POST", "/save_settings", {
            botAPI: $("bot-api").value,
            danbooruLogin: $("danbooru-login").value,
            danbooruKey: $("danbooru-key").value,
            displayName,
            timezone: $("time-zone").value,
        });
        timezone = $("time-zone").value;
        $("username").textContent = displayName;
        $("settingsDialog").close();
        tick();
        await renderChannels();
        toast("Настройки сохранены");
    });
});

// ---------- обработчики ----------
$("time-zone").append(...ZONES.map(z => new Option(zoneLabel(z), z)));
$("settingsButton").onclick = openSettings;
$("settingsForm").onsubmit = saveSettings;
$("logoutButton").onclick = guard(async () => { await request("POST", "/logout"); location.href = "/login_page"; });

$("addChannelButton").onclick = () => { $("channelForm").reset(); $("channelDialog").showModal(); };
$("channelForm").onsubmit = guard(async (event) => {
    event.preventDefault();
    await busy($("addChannelSubmit"), async () => {
        await api.addChannel($("channelLink").value.trim(), $("channelId").value.trim());
        $("channelDialog").close();
        await renderChannels();
        toast("Канал добавлен");
    });
});

document.querySelectorAll("[data-close]").forEach(b => b.onclick = () => b.closest("dialog").close());

$("backButton").onclick = $("cancelButton").onclick = () => $("editor").close(); // «Назад» — задел под черновики
$("parseButton").onclick = parse;
$("linkInput").onkeydown = (e) => { if (e.key === "Enter") parse(); };
$("linkInput").onpaste = () => setTimeout(parse); // ждём, пока вставленный текст появится в поле
$("postText").oninput = updateCounter;
$("scheduleButton").onclick = schedule;
$("deleteButton").onclick = guard(async () => {
    if (!confirm("Удалить отложенный пост?")) return;
    const {id, channel} = draft;
    await busy($("deleteButton"), async () => {
        await api.deletePost(id);
        $("editor").close();
        await renderCalendar(channel, channel.body);
    });
});
$("fileInput").onchange = guard(async (e) => {
    const current = draft;
    for (const file of [...e.target.files].slice(0, MAX_PHOTOS - current.photos.length)) {
        current.photos.push(await api.upload(file));
    }
    e.target.value = "";
    if (current === draft) { renderPhotos(); updateCounter(); }
});
$("dateInput").onchange = guard(async (e) => {
    if (!e.target.value) return;
    const [year, month, day] = e.target.value.split("-").map(Number);
    if (isPastDay(year, month, day)) {
        e.target.value = `${draft.year}-${pad(draft.month)}-${pad(draft.day)}`;
        return toast("Невозможно выбрать прошедший день");
    }
    Object.assign(draft, {year, month, day, hour: null});
    await renderEditorHours();
});

guard(async () => {
    try { await loadSettings(); } finally {
        tick();
        setInterval(tick, 10000);
        setInterval(guard(async () => {
            if (document.hidden || document.querySelector("dialog[open]")) return;
            for (const channel of openChannels) {
                if (views.get(channel.id).open) await renderCalendar(channel, channel.body);
            }
        }), 60000);
        await renderChannels();
    }
})();
