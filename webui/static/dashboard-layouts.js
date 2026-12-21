(() => {
    "use strict";

    const root = document.documentElement;
    const selector = document.getElementById("dashboard-layout-select");
    const sidebar = document.getElementById("sidebar-nav");
    const wiiRoot = document.getElementById("wii-navigation");
    const wiiBar = document.getElementById("wii-bar");
    const ps3Root = document.getElementById("ps3-navigation");
    const ps3Options = document.getElementById("ps3-options");
    const allowed = new Set(["original", "wii", "ps3"]);
    const SVG = "http://www.w3.org/2000/svg";

    // Line icons for each nav group; anything unknown gets a plain ring.
    const ICONS = {
        overview: "M3 11l9-7 9 7M5 10v10h5v-6h4v6h5V10",
        insights: "M5 20V10M12 20V4M19 20v-7",
        moderation: "M12 3L5 6v5c0 4.5 3 8 7 10 4-2 7-5.5 7-10V6z",
        community: "M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM3 20c0-3.3 2.7-6 6-6s6 2.7 6 6M17 11a2.5 2.5 0 1 0 0-5M17 14c2.5 0 4.5 2 4.5 5",
        fun: "M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z",
        tools: "M4 7h10M18 7h2M4 17h2M10 17h10M14 5v4M8 15v4",
        integrations: "M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1",
        settings: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"
    };

    function icon(groupId, className) {
        const svg = document.createElementNS(SVG, "svg");
        svg.setAttribute("viewBox", "0 0 24 24");
        svg.setAttribute("aria-hidden", "true");
        svg.setAttribute("class", className);
        const path = document.createElementNS(SVG, "path");
        path.setAttribute("d", ICONS[groupId] || "M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16z");
        svg.appendChild(path);
        return svg;
    }

    // Built once from the permission-filtered sidebar, so these menus can never
    // list a page the original navigation would hide.
    const groups = sidebar ? Array.from(sidebar.querySelectorAll(":scope > .nav-group")).map((element) => {
        const title = element.querySelector(":scope > .nav-group-title");
        const links = Array.from(element.querySelectorAll(":scope > .nav-group-items > a.nav-link"));
        return {
            id: element.dataset.group || "overview",
            name: title ? title.textContent.replace(/[⌄⌃]/g, "").trim() : "Overview",
            links
        };
    }).filter((group) => group.links.length) : [];

    const linkText = (source) => {
        const text = source.querySelector(".nav-text");
        // Footer links have no .nav-text; drop their leading emoji.
        return (text ? text.textContent : source.textContent).trim().replace(/^[^\p{L}\p{N}]+/u, "");
    };
    // The PS3 menu also gets a Settings category (Dashboard Settings, where
    // the theme is chosen, and the source code link), like the real XMB.
    const footerLinks = Array.from(document.querySelectorAll(".sidebar-footer > a"));
    const ps3Groups = footerLinks.length ? groups.concat([{ id: "settings", name: "Settings", links: footerLinks }]) : groups;
    const isCurrent = (source) => source.classList.contains("active");
    const startGroup = (list = groups) => list.find((group) => group.links.some(isCurrent)) || list[0];

    function buildWiiMenu() {
        if (!wiiRoot || !groups.length) return;
        const grid = document.getElementById("wii-channel-grid");
        const name = document.getElementById("wii-group-name");
        const dots = document.getElementById("wii-dots");
        const previous = document.getElementById("wii-page-previous");
        const next = document.getElementById("wii-page-next");
        let index = groups.indexOf(startGroup());

        function draw() {
            const group = groups[index];
            name.textContent = group.name;
            grid.replaceChildren();
            group.links.forEach((source) => {
                const tile = document.createElement("a");
                tile.className = "wii-channel";
                tile.href = source.getAttribute("href");
                tile.dataset.group = group.id;
                if (isCurrent(source)) tile.setAttribute("aria-current", "page");
                const label = document.createElement("span");
                label.className = "wii-channel-label";
                label.textContent = linkText(source);
                const mark = document.createElement("span");
                mark.className = "wii-channel-mark";
                mark.setAttribute("aria-hidden", "true");
                mark.textContent = label.textContent.charAt(0).toUpperCase();
                tile.append(mark, label);
                grid.appendChild(tile);
            });
            dots.replaceChildren();
            groups.forEach((other, position) => {
                const dot = document.createElement("button");
                dot.type = "button";
                dot.className = "wii-dot";
                dot.setAttribute("aria-label", other.name);
                if (position === index) dot.setAttribute("aria-current", "true");
                dot.addEventListener("click", () => { index = position; draw(); });
                dots.appendChild(dot);
            });
        }

        previous.addEventListener("click", () => { index = (index - 1 + groups.length) % groups.length; draw(); });
        next.addEventListener("click", () => { index = (index + 1) % groups.length; draw(); });
        draw();
    }

    function buildPs3Menu() {
        if (!ps3Root || !ps3Options || !ps3Groups.length) return;
        const bar = document.getElementById("ps3-category-bar");
        let selected = startGroup(ps3Groups);

        function drawOptions() {
            ps3Options.replaceChildren();
            selected.links.forEach((source) => {
                const link = document.createElement("a");
                link.className = "ps3-option";
                link.href = source.getAttribute("href");
                link.textContent = linkText(source);
                if (source.target) { link.target = source.target; link.rel = source.rel; }
                if (isCurrent(source)) link.setAttribute("aria-current", "page");
                ps3Options.appendChild(link);
            });
        }

        ps3Groups.forEach((group) => {
            const button = document.createElement("button");
            button.type = "button";
            button.className = "ps3-category";
            button.setAttribute("aria-pressed", String(group === selected));
            const label = document.createElement("span");
            label.className = "ps3-category-name";
            label.textContent = group.name;
            button.append(icon(group.id, "ps3-category-icon"), label);
            button.addEventListener("click", () => {
                selected = group;
                bar.querySelectorAll(".ps3-category").forEach((item) => item.setAttribute("aria-pressed", String(item === button)));
                drawOptions();
            });
            bar.appendChild(button);
        });
        drawOptions();
    }

    // Both console skins show a real clock, like the originals.
    function startClocks() {
        const time = document.getElementById("wii-clock");
        const date = document.getElementById("wii-date");
        const ps3 = document.getElementById("ps3-clock");
        const tick = () => {
            const now = new Date();
            const hm = now.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
            const day = now.toLocaleDateString([], { weekday: "short", month: "numeric", day: "numeric" });
            if (time) time.textContent = hm;
            if (date) date.textContent = day;
            if (ps3) ps3.textContent = `${now.toLocaleDateString([], { month: "numeric", day: "numeric" })}  ${hm}`;
        };
        tick();
        setInterval(tick, 15000);
    }

    function setLayout(mode, persist) {
        const next = allowed.has(mode) ? mode : "original";
        root.dataset.dashboardLayout = next;
        if (selector) selector.value = next;
        const hasMenu = groups.length > 0;
        if (wiiRoot) wiiRoot.hidden = !(next === "wii" && hasMenu);
        if (wiiBar) wiiBar.hidden = next !== "wii";
        const hasPs3Menu = ps3Groups.length > 0;
        if (ps3Root) ps3Root.hidden = !(next === "ps3" && hasPs3Menu);
        if (ps3Options) ps3Options.hidden = !(next === "ps3" && hasPs3Menu);
        if (persist) {
            try { localStorage.setItem("reedmuhn-dashboard-layout", next); } catch (error) { /* Keep this page's selection. */ }
        }
    }

    buildWiiMenu();
    buildPs3Menu();
    startClocks();
    setLayout(root.dataset.dashboardLayout || "original", false);
    if (selector) selector.addEventListener("change", () => setLayout(selector.value, true));
})();
