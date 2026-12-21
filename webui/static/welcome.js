// Live preview for the welcome and goodbye messages. Mirrors the plain
// string replacement in core/utils.py format_welcome_message, with example
// values. Static file because the CSP forbids inline scripts; text goes in
// with textContent so nothing typed is treated as HTML.
(function () {
    document.querySelectorAll(".greeting-input").forEach(function (input) {
        var out = document.getElementById(input.dataset.preview);
        if (!out) return;
        var goodbye = out.dataset.goodbye === "1";
        var values = {
            "{mention}": goodbye ? "NewMember" : "@NewMember",
            "{user}": goodbye ? "NewMember" : "@NewMember",
            "{user(name)}": "newmember",
            "{user(proper)}": "NewMember",
            "{user(id)}": "123456789012345678",
            "{server}": out.dataset.server || "your server",
            "{server(id)}": "987654321098765432",
            "{server(members)}": out.dataset.members || "100",
        };
        function render() {
            var text = input.value.trim();
            if (!text) {
                out.textContent = "Type a message to see how it will look.";
                out.className = "muted";
                return;
            }
            Object.keys(values).forEach(function (token) { text = text.split(token).join(values[token]); });
            out.textContent = text;
            out.className = "";
        }
        input.addEventListener("input", render);
        render();
    });
})();
