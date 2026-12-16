"use strict";

window.ribbonAttachmentURL = (source) => {
    const match = /^attachments\/([^/]+)$/u.exec(source ?? "");
    if (!match) return null;
    try {
        const name = decodeURIComponent(match[1]);
        if (name.startsWith(".") || /[/\\]/u.test(name) || !/\.(png|jpe?g|gif|webp)$/iu.test(name)) return null;
        return "ribbon-image://attachment/" + encodeURIComponent(name);
    } catch {
        return null;
    }
};
