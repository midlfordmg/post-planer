// Все запросы к серверу идут через этот файл. Описание маршрутов: API.md
async function request(method, url, body) {
    const isForm = body instanceof FormData;
    const res = await fetch(url, {
        method,
        headers: body && !isForm ? {"Content-Type": "application/json"} : {},
        body: isForm || !body ? body : JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.message || `Ошибка сервера (${res.status})`);
    return data;
}

const api = {
    getChannels: () => request("GET", "/api/channels"),
    addChannel: (link, channelId) => request("POST", "/api/channels", {link, channel_id: channelId}),
    getPosts: (channel, year, month) => request("GET", `/api/channels/${channel}/posts?year=${year}&month=${month}`),
    savePost: (channel, post) => post.id
        ? request("PUT", `/api/posts/${post.id}`, post)
        : request("POST", `/api/channels/${channel}/posts`, post),
    deletePost: (id) => request("DELETE", `/api/posts/${id}`),
    parseLink: (url, channel) => request("POST", "/api/parse", {url, channel}),
    upload: async (file) => {
        const form = new FormData();
        form.append("file", file);
        return (await request("POST", "/api/upload", form)).url;
    },
};

// Пока идёт запрос, кнопка крутит индикатор и не реагирует на повторные нажатия
async function busy(button, action) {
    if (button.classList.contains("loading")) return;
    button.classList.add("loading");
    button.disabled = true;
    try {
        return await action();
    } finally {
        button.classList.remove("loading");
        button.disabled = false;
    }
}
