// Дополняет подпись данными из новой ссылки, не трогая написанное вручную
const TAGS_LINE = /^\s*#[\p{L}\p{N}_@]+(\s+#[\p{L}\p{N}_@]+)*\s*$/u;
const CREDIT_LINE = /^(by .+ \| )?from (Danbooru|Pixiv|X)$/i;
const LINK_LINE = /^https?:\/\/\S+$/;

// Разные написания ссылки на одну и ту же работу дают один ключ
function linkKey(link) {
    const work = link.match(/(?:x|twitter)\.com\/[^/]+\/status\/(\d+)/i);
    if (work) return "x:" + work[1];
    const art = link.match(/pixiv\.net\/(?:\w+\/)?artworks\/(\d+)/i);
    if (art) return "pixiv:" + art[1];
    return link.trim().replace(/\/+$/, "").toLowerCase();
}

const hasLink = (text, link) => text.split(/\s+/).some(word => linkKey(word) === linkKey(link));

function mergeCaption(text, post) {
    if (!text.trim()) return post.text;
    const blocks = text.trim().split(/\n\s*\n/).map(b => b.split("\n"));
    const tags = new Set((text.match(/#[\p{L}\p{N}_]+/gu) || []).map(t => t.toLowerCase()));
    const isNew = (tag) => !tags.has(tag.split("@")[0].toLowerCase());
    const characters = post.characters.filter(isNew);
    const franchises = post.franchises.filter(isNew);

    // Блоки из одних хештегов: сначала персонажи, за ними франшизы
    const tagBlocks = blocks.filter(b => b.every(line => TAGS_LINE.test(line)));
    let characterBlock = tagBlocks[0];
    let franchiseBlock = tagBlocks[1];
    if (tagBlocks.length === 1) {
        const only = characterBlock.join(" ").toLowerCase().split(/\s+/);
        const isFranchise = post.franchises.some(f => only.includes(f.toLowerCase()))
            || characterBlock.some(line => line.trim().split(/\s+/).length > 1);
        if (isFranchise) [characterBlock, franchiseBlock] = [undefined, characterBlock];
    }

    const firstCredit = () => {
        const i = blocks.findIndex(b => b.some(line => CREDIT_LINE.test(line.trim()) || LINK_LINE.test(line.trim())));
        return i < 0 ? blocks.length : i;
    };
    if (characters.length) {
        if (characterBlock) characterBlock.push(...characters);
        else blocks.splice(franchiseBlock ? blocks.indexOf(franchiseBlock) : firstCredit(), 0, characters);
    }
    if (franchises.length) {
        if (franchiseBlock) franchiseBlock[franchiseBlock.length - 1] += " " + franchises.join(" ");
        else blocks.splice(firstCredit(), 0, [franchises.join(" ")]);
    }

    // Строка об авторе и ссылка добавляются рядом с уже имеющимися
    const addLine = (line, pattern, before) => {
        const block = blocks.findLast(b => b.some(l => pattern.test(l.trim())));
        if (block) block.splice(block.findLastIndex(l => pattern.test(l.trim())) + 1, 0, line);
        else blocks.splice(before(), 0, [line]);
    };
    const lines = blocks.flat().map(l => l.trim().toLowerCase());
    if (!lines.includes(post.credit.toLowerCase())) {
        addLine(post.credit, CREDIT_LINE, firstCredit);
    }
    if (!hasLink(text, post.link)) addLine(post.link, LINK_LINE, () => blocks.length);

    return blocks.map(b => b.join("\n")).join("\n\n");
}
