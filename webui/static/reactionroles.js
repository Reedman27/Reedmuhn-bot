// Reaction-role builder: emoji picker, "add another role" rows and a live
// preview. Kept in a static file (rather than an inline <script> block)
// because the dashboard's Content-Security-Policy is default-src 'self' with
// no 'unsafe-inline'. The page works without it: every row is a plain form
// field, and the server validates everything.
(function () {
    var EMOJI = [
        "✅", "❌", "❓", "❗", "⭐", "🔥", "💯", "🎉", "🎮", "🎨",
        "🎵", "🎬", "📚", "📸", "⚽", "🏀", "🏆", "🎲", "🧩", "🛡️",
        "⚔️", "🗡️", "🏹", "🔮", "💎", "🌙", "☀️", "🌈", "❤️", "🧡",
        "💛", "💚", "💙", "💜", "🖤", "🤍", "👍", "👎", "👋", "🙌",
        "🙏", "💪", "🐱", "🐶", "🐉", "🦊", "🐺", "🦉", "🐝", "🦋",
    ];

    // ---- emoji picker: fills whichever emoji box was focused last ----
    var picker = document.getElementById("emoji-picker");
    var lastEmojiInput = document.querySelector(".rr-row .rr-emoji") || document.querySelector(".rr-emoji");
    document.querySelectorAll(".rr-emoji").forEach(function (input) {
        input.addEventListener("focus", function () { lastEmojiInput = input; });
    });
    if (picker) {
        EMOJI.forEach(function (e) {
            var btn = document.createElement("button");
            btn.type = "button";
            btn.textContent = e;
            btn.setAttribute("aria-label", "Use " + e);
            btn.addEventListener("click", function () {
                if (!lastEmojiInput) return;
                lastEmojiInput.value = e;
                lastEmojiInput.dispatchEvent(new Event("input", { bubbles: true }));
                // Move on to that row's role picker, the natural next step.
                var row = lastEmojiInput.closest(".rr-row");
                var role = row && row.querySelector(".rr-role");
                if (role) role.focus();
            });
            picker.appendChild(btn);
        });
    }

    var form = document.getElementById("rr-form");
    if (!form) return;
    var rows = Array.prototype.slice.call(form.querySelectorAll(".rr-row"));
    var addRow = document.getElementById("rr-add-row");

    function rowFilled(row) {
        return row.querySelector(".rr-emoji").value.trim() !== "" || row.querySelector(".rr-role").value !== "";
    }

    // ---- show filled rows plus one empty one; "Add another role" reveals more ----
    var lastShown = 0;
    rows.forEach(function (row, i) { if (rowFilled(row)) lastShown = i; });
    var visible = Math.max(lastShown + 1, 3);
    rows.forEach(function (row, i) { row.hidden = i >= visible; });
    function syncAddButton() {
        if (addRow) addRow.hidden = !rows.some(function (r) { return r.hidden; });
    }
    if (addRow) {
        addRow.addEventListener("click", function () {
            var next = rows.find(function (r) { return r.hidden; });
            if (next) {
                next.hidden = false;
                next.querySelector(".rr-emoji").focus();
            }
            syncAddButton();
        });
    }
    syncAddButton();

    // ---- live preview, built with textContent so nothing typed is treated as HTML ----
    var title = document.getElementById("rr-title");
    var description = document.getElementById("rr-description");
    var pTitle = document.getElementById("rr-preview-title");
    var pDescription = document.getElementById("rr-preview-description");
    var pList = document.getElementById("rr-preview-list");

    function render() {
        pTitle.textContent = title.value.trim() || "Reaction Roles";
        pDescription.textContent = description.value.trim() || "React below to add/remove a role.";
        while (pList.firstChild) pList.removeChild(pList.firstChild);
        var count = 0;
        var seen = {};
        rows.forEach(function (row) {
            var emoji = row.querySelector(".rr-emoji").value.trim();
            var select = row.querySelector(".rr-role");
            if (!emoji || !select.value) return;
            var li = document.createElement("li");
            var label = select.options[select.selectedIndex].textContent;
            li.textContent = emoji + "  " + label;
            if (seen[emoji]) {
                li.className = "error";
                li.textContent += "  (this emoji is already used)";
            }
            seen[emoji] = true;
            pList.appendChild(li);
            count += 1;
        });
        if (!count) {
            var empty = document.createElement("li");
            empty.className = "muted";
            empty.textContent = "Add an emoji and a role to see them here.";
            pList.appendChild(empty);
        }
    }
    form.addEventListener("input", render);
    form.addEventListener("change", render);
    render();
})();
