/* Todos page. The server sends the full state as JSON; every action posts to one
   endpoint and gets fresh state back. This file draws the state and animates changes. */
(function () {
    "use strict";

    var app = document.getElementById("todosApp");
    if (!app) { return; }

    var apiUrl = app.dataset.api;
    var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    var state = JSON.parse(document.getElementById("todo-state").textContent);
    var PRAISE = ["Nice!", "Great job!", "Crushing it!", "Awesome!", "Boom!", "Keep going!", "Yes!"];
    var SECTIONS = [
        { status: "active", title: "To do" },
        { status: "done", title: "Done" },
        { status: "upcoming", title: "Coming up" }
    ];
    var WEEKDAY_LETTERS = ["M", "T", "W", "T", "F", "S", "S"];

    function $(id) { return document.getElementById(id); }

    function esc(value) {
        return String(value === null || value === undefined ? "" : value)
            .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
    }

    function csrfToken() {
        var field = app.querySelector("[name=csrfmiddlewaretoken]");
        if (field && field.value) { return field.value; }
        var match = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
        return match ? decodeURIComponent(match[1]) : "";
    }

    function openDialog(dialog) {
        if (typeof dialog.showModal === "function") { dialog.showModal(); }
        else { dialog.setAttribute("open", ""); }
    }

    function closeDialog(dialog) {
        if (typeof dialog.close === "function") { dialog.close(); }
        else { dialog.removeAttribute("open"); }
    }

    /* ---------------------------------------------------------------
       Toast + API
    --------------------------------------------------------------- */
    var toastTimer = null;
    function toast(message) {
        var el = $("toast");
        el.textContent = message;
        el.hidden = false;
        el.classList.remove("show");
        void el.offsetWidth;
        el.classList.add("show");
        clearTimeout(toastTimer);
        toastTimer = setTimeout(function () { el.hidden = true; }, 3200);
    }

    function api(payload) {
        return fetch(apiUrl, {
            method: "POST",
            credentials: "same-origin",
            headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": csrfToken(),
                "X-Requested-With": "XMLHttpRequest"
            },
            body: JSON.stringify(payload)
        }).then(function (response) {
            return response.json().catch(function () { return {}; }).then(function (data) {
                if (!response.ok) {
                    toast(data.error || "Something went wrong. Please try again.");
                    return null;
                }
                if (!data.state) {
                    toast("Please log in again.");
                    return null;
                }
                return data;
            });
        }).catch(function () {
            toast("Can't reach the server. Check your connection.");
            return null;
        });
    }

    /* ---------------------------------------------------------------
       Numbers that count up
    --------------------------------------------------------------- */
    function countTo(el, to) {
        var from = Number(el.textContent) || 0;
        if (reduceMotion || from === to) { el.textContent = to; return; }
        var start = null;
        var duration = 600;
        function step(now) {
            if (start === null) { start = now; }
            var t = Math.min(1, (now - start) / duration);
            var eased = 1 - Math.pow(1 - t, 3);
            el.textContent = Math.round(from + (to - from) * eased);
            if (t < 1) { requestAnimationFrame(step); }
        }
        requestAnimationFrame(step);
    }

    /* ---------------------------------------------------------------
       Header ring + chart
    --------------------------------------------------------------- */
    var CIRC = 2 * Math.PI * 34;
    var ringFill = $("ringFill");
    ringFill.style.strokeDasharray = CIRC.toFixed(2);
    ringFill.style.strokeDashoffset = CIRC.toFixed(2);

    function renderHeader() {
        var total = state.today_total;
        var done = state.today_done;
        var ratio = total ? done / total : 0;
        // Next frame so the ring animates from where it was
        requestAnimationFrame(function () {
            ringFill.style.strokeDashoffset = (CIRC * (1 - ratio)).toFixed(2);
        });
        $("ring").classList.toggle("complete", total > 0 && done === total);
        $("ring").setAttribute("aria-label", "Today: " + done + " of " + total + " done");
        countTo($("ringDone"), done);
        countTo($("ringTotal"), total);

        var line;
        if (state.todos.length === 0) { line = "Add your first todo to get going."; }
        else if (total === 0) { line = "Nothing due today. Enjoy the break!"; }
        else if (done === total) { line = "Daily goal complete! 🎉"; }
        else { line = (total - done) + " left today. You've got this!"; }
        $("headLine").textContent = line;
    }

    var chartBuilt = false;
    function renderChart() {
        var bars = $("bars");
        var days = state.last_14;
        var max = Math.max(1, Math.max.apply(null, days.map(function (d) { return d.count; })));
        var total = days.reduce(function (sum, d) { return sum + d.count; }, 0);

        if (!chartBuilt) {
            bars.innerHTML = days.map(function (d, i) {
                return '<div class="bar_col' + (d.today ? " today" : "") + '" style="--i:' + i + '">' +
                    '<span class="bar_value"></span>' +
                    '<div class="bar_track"><div class="bar_rect" style="height:0"></div></div>' +
                    '<span class="bar_day">' + esc(d.label) + "</span></div>";
            }).join("");
            chartBuilt = true;
            // let the zero-height frame paint, then grow
            requestAnimationFrame(function () { requestAnimationFrame(fillBars); });
        } else {
            fillBars();
        }

        function fillBars() {
            Array.prototype.forEach.call(bars.children, function (col, i) {
                var d = days[i];
                var rect = col.querySelector(".bar_rect");
                rect.style.height = d.count ? Math.max(8, (d.count / max) * 100) + "%" : "4px";
                rect.classList.toggle("zero", d.count === 0);
                col.querySelector(".bar_value").textContent = d.count || "";
                col.title = d.title + ": " + d.count + " finished";
            });
        }

        $("chartSummary").textContent = total
            ? total + " finished in 14 days"
            : "Finish a todo and it shows up here";
        bars.setAttribute("aria-label", "Todos finished each day for the last 14 days: " + total + " in total");
    }

    /* ---------------------------------------------------------------
       Cards
    --------------------------------------------------------------- */
    var CHECK_SVG = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7"/></svg>';

    function linkChips(t) {
        var out = "";
        if (t.link.type === "streak") {
            out += '<span class="chip chip-link">🔥 Follows ' + esc(t.link.streak) + " streak</span>";
        } else if (t.link.type === "external") {
            var name = esc(t.link.name || "Course");
            if (t.link.url && /^https?:\/\//i.test(t.link.url)) {
                out += '<a class="chip chip-link" href="' + esc(t.link.url) + '" target="_blank" rel="noopener noreferrer">🌐 ' + name + " ↗</a>";
            } else {
                out += '<span class="chip chip-link">🌐 ' + name + "</span>";
            }
            out += '<button type="button" class="chip chip-btn" data-act="hook">🔌 Connect</button>';
        }
        return out;
    }

    function partsHtml(t) {
        if (t.link.type === "streak") { return ""; }
        var rows = t.parts.map(function (p) {
            return '<li class="part' + (p.done ? " done" : "") + '" data-part="' + p.id + '">' +
                '<button type="button" class="pcheck" data-act="part" aria-pressed="' + p.done + '" aria-label="' + (p.done ? "Untick" : "Tick") + ' step: ' + esc(p.title) + '">' + CHECK_SVG + "</button>" +
                '<span class="ptext">' + esc(p.title) + "</span>" +
                '<button type="button" class="pdel" data-act="delpart" aria-label="Remove step ' + esc(p.title) + '">×</button></li>';
        }).join("");
        var adder = '<li class="part_add"><input class="part_input" maxlength="200" placeholder="Add a step" aria-label="Add a step" autocomplete="off">' +
            '<button type="button" class="part_add_btn" data-act="addpart" aria-label="Add step">+</button></li>';
        if (t.status === "upcoming") { return rows ? '<ul class="parts">' + rows + "</ul>" : ""; }
        return '<ul class="parts">' + rows + adder + "</ul>";
    }

    function sliderHtml(t) {
        if (t.link.type !== "external" || t.status === "upcoming") { return ""; }
        return '<label class="progress_slider"><span>Progress</span>' +
            '<input type="range" min="0" max="100" step="5" value="' + t.percent + '" data-act="slider" aria-label="Progress on ' + esc(t.link.name || "course") + '">' +
            '<output>' + t.percent + "%</output></label>";
    }

    function weekHtml(t) {
        if (!t.week.length) { return ""; }
        return '<div class="week" aria-label="Last 7 days">' + t.week.map(function (d) {
            return '<span class="wd' + (d.done ? " done" : "") + (d.today ? " today" : "") + '"><i>' + (d.done ? "✓" : "") + "</i><b>" + esc(d.label) + "</b></span>";
        }).join("") + "</div>";
    }

    function cardInner(t, startPercent) {
        var chips = "";
        if (t.repeat !== "none") { chips += '<span class="chip chip-repeat">🔁 ' + esc(t.repeat_label) + "</span>"; }
        if (t.date_label) { chips += '<span class="chip' + (t.overdue ? " chip-warn" : "") + '">📅 ' + esc(t.date_label) + "</span>"; }
        if (t.chain > 0) { chips += '<span class="chip chip-fire">🔥 ' + t.chain + " in a row</span>"; }
        if (t.parts.length) {
            var doneParts = t.parts.filter(function (p) { return p.done; }).length;
            chips += '<span class="chip">☑ ' + doneParts + "/" + t.parts.length + " steps</span>";
        }
        chips += linkChips(t);

        var checkLabel = t.complete ? "Mark not done" : "Mark done";
        var checkInner = t.link.type === "streak" && !t.complete ? '<span class="lockmark">🔗</span>' : CHECK_SVG;

        return '<div class="tc_main">' +
            '<span class="check_wrap"><button type="button" class="check' + (t.complete ? " on" : "") + (t.can_toggle ? "" : " locked") +
            '" data-act="toggle" aria-pressed="' + t.complete + '" aria-label="' + checkLabel + ": " + esc(t.title) + '">' + checkInner + "</button></span>" +
            '<div class="tc_body"><h3 class="tc_title">' + esc(t.title) + '</h3><div class="tc_chips">' + chips + "</div></div>" +
            '<button type="button" class="tc_delete" data-act="delete" aria-label="Delete ' + esc(t.title) + '">🗑</button>' +
            "</div>" +
            '<div class="bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' + t.percent + '" aria-label="Progress">' +
            '<div class="bar_fill" style="width:' + startPercent + '%"><i class="bar_shine"></i></div>' +
            '<span class="bar_label">' + t.percent + "%</span></div>" +
            partsHtml(t) + sliderHtml(t) + weekHtml(t);
    }

    function findTodo(id) {
        for (var i = 0; i < state.todos.length; i++) {
            if (state.todos[i].id === id) { return state.todos[i]; }
        }
        return null;
    }

    function patchCard(el, t, isNew) {
        var sig = JSON.stringify(t);
        if (el.dataset.sig === sig) { return; }

        var prevPercent = isNew ? 0 : Number(el.dataset.percent || 0);
        var active = document.activeElement;
        var refocus = null;
        if (active && el.contains(active) && active.classList.contains("part_input")) {
            refocus = { value: active.value };
        }

        el.dataset.sig = sig;
        el.dataset.percent = t.percent;
        el.dataset.status = t.status;
        el.className = "todo_card status-" + t.status + (t.complete ? " is-complete" : "") + (t.overdue ? " is-overdue" : "") + (isNew ? " enter" : "");
        el.innerHTML = cardInner(t, prevPercent);

        var fill = el.querySelector(".bar_fill");
        // Two frames: paint the old width, then move to the new one so it animates
        requestAnimationFrame(function () {
            requestAnimationFrame(function () { fill.style.width = t.percent + "%"; });
        });

        if (refocus) {
            var input = el.querySelector(".part_input");
            if (input) { input.focus(); }
        }
    }

    var list = $("todoList");
    var sectionEls = {};
    SECTIONS.forEach(function (section) {
        var wrap = document.createElement("div");
        wrap.className = "todo_section";
        wrap.hidden = true;
        wrap.innerHTML = '<h2 class="section_title">' + section.title + '</h2><div class="todo_items"></div>';
        list.appendChild(wrap);
        sectionEls[section.status] = { wrap: wrap, items: wrap.querySelector(".todo_items") };
    });

    var firstRender = true;
    var moveTimer = null;

    function cardFor(id) {
        return list.querySelector('.todo_card[data-id="' + id + '"]');
    }

    // Draw the state. With holdMoves, cards that changed section stay put for a beat so
    // the finish animation can play before they slide into their new place.
    function reconcile(holdMoves) {
        var wanted = {};
        state.todos.forEach(function (t) { wanted[t.id] = true; });

        Array.prototype.forEach.call(list.querySelectorAll(".todo_card"), function (el) {
            if (!wanted[el.dataset.id]) { el.remove(); }
        });

        var needsMove = false;
        var index = 0;

        SECTIONS.forEach(function (section) {
            var target = sectionEls[section.status];
            var items = state.todos.filter(function (t) { return t.status === section.status; });

            items.forEach(function (t, position) {
                var el = cardFor(t.id);
                var isNew = !el;
                if (isNew) {
                    el = document.createElement("article");
                    el.dataset.id = t.id;
                    el.style.setProperty("--i", firstRender ? index : 0);
                }
                patchCard(el, t, isNew);
                index++;

                var inPlace = el.parentNode === target.items && target.items.children[position] === el;
                if (!inPlace) {
                    if (!isNew && holdMoves) { needsMove = true; return; }
                    if (!isNew) { el.classList.add("moved"); setTimeout(function () { el.classList.remove("moved"); }, 900); }
                    target.items.insertBefore(el, target.items.children[position] || null);
                }
            });

            // While a finished card waits to move, leave section headings alone
            if (!holdMoves) { target.wrap.hidden = items.length === 0; }
        });

        $("emptyState").hidden = state.todos.length > 0;
        firstRender = false;

        clearTimeout(moveTimer);
        if (needsMove) {
            moveTimer = setTimeout(function () { reconcile(false); }, reduceMotion ? 0 : 1100);
        }
    }

    /* ---------------------------------------------------------------
       Celebrations
    --------------------------------------------------------------- */
    function sparkles(host) {
        if (reduceMotion || !host) { return; }
        for (var i = 0; i < 10; i++) {
            var spark = document.createElement("i");
            spark.className = "spark";
            spark.style.setProperty("--a", (i * 36 + Math.random() * 20) + "deg");
            spark.style.setProperty("--d", (30 + Math.random() * 18) + "px");
            spark.style.setProperty("--c", ["#84d8ff", "#ffc800", "#1cb0f6", "#ff9600", "#ce82ff"][i % 5]);
            host.appendChild(spark);
            (function (node) { setTimeout(function () { node.remove(); }, 800); })(spark);
        }
        var burst = document.createElement("i");
        burst.className = "burst";
        host.appendChild(burst);
        setTimeout(function () { burst.remove(); }, 700);
    }

    function floatPraise(card) {
        if (reduceMotion || !card) { return; }
        var bubble = document.createElement("div");
        bubble.className = "praise";
        bubble.textContent = PRAISE[Math.floor(Math.random() * PRAISE.length)];
        card.appendChild(bubble);
        setTimeout(function () { bubble.remove(); }, 1300);
    }

    var bannerTimer = null;
    function celebrate(kind, id) {
        var card = cardFor(id);
        if (card) {
            var check = card.querySelector(".check");
            if (check) { check.classList.add("pop"); }
            card.classList.add("glow");
            setTimeout(function () { card.classList.remove("glow"); }, 1200);
            sparkles(card.querySelector(".check_wrap"));
            floatPraise(card);
        }

        if (kind === "all") {
            var banner = $("goalBanner");
            $("goalText").textContent = " You finished all " + state.today_total + " of today's todos.";
            banner.hidden = false;
            banner.classList.remove("show");
            void banner.offsetWidth;
            banner.classList.add("show");
            clearTimeout(bannerTimer);
            bannerTimer = setTimeout(function () { banner.classList.remove("show"); banner.hidden = true; }, 4200);

            if (typeof confetti === "function" && !reduceMotion) {
                var colors = ["#84d8ff", "#ffc800", "#1cb0f6", "#ff9600", "#ce82ff"];
                confetti({ particleCount: 110, spread: 80, startVelocity: 50, origin: { x: 0.5, y: 0.35 }, colors: colors });
                setTimeout(function () {
                    confetti({ particleCount: 60, spread: 100, angle: 60, origin: { x: 0, y: 0.7 }, colors: colors });
                    confetti({ particleCount: 60, spread: 100, angle: 120, origin: { x: 1, y: 0.7 }, colors: colors });
                }, 250);
            }
        }
    }

    /* ---------------------------------------------------------------
       Applying a server response
    --------------------------------------------------------------- */
    function apply(data) {
        var before = {};
        state.todos.forEach(function (t) { before[t.id] = t.status; });
        state = data.state;
        var statusChanged = state.todos.some(function (t) { return before[t.id] && before[t.id] !== t.status; });

        renderHeader();
        renderChart();
        reconcile(statusChanged);

        if (data.celebrate) { celebrate(data.celebrate, data.completed_id); }
    }

    var busy = {};
    function run(key, payload, after) {
        if (busy[key]) { return; }
        busy[key] = true;
        api(payload).then(function (data) {
            busy[key] = false;
            if (data) {
                apply(data);
                if (after) { after(data); }
            }
        });
    }

    /* ---------------------------------------------------------------
       Card interactions (one delegated listener)
    --------------------------------------------------------------- */
    var deleteArm = null;

    list.addEventListener("click", function (event) {
        var button = event.target.closest("[data-act]");
        if (!button || button.tagName === "INPUT") { return; }
        var card = button.closest(".todo_card");
        if (!card) { return; }
        var id = Number(card.dataset.id);
        var todo = findTodo(id);
        var act = button.dataset.act;

        if (act === "toggle") {
            if (!todo) { return; }
            if (todo.link.type === "streak") {
                toast("This todo follows the " + todo.link.streak + " streak. Complete the streak to finish it.");
                return;
            }
            if (todo.status === "upcoming") { toast("Not due yet. It opens on its next day."); return; }
            if (!reduceMotion) { button.classList.add("squish"); setTimeout(function () { button.classList.remove("squish"); }, 220); }
            run("t" + id, { action: "toggle", id: id });
        }

        if (act === "part") {
            var partId = Number(button.closest(".part").dataset.part);
            if (todo && todo.status === "upcoming") { toast("Not due yet. It opens on its next day."); return; }
            run("p" + partId, { action: "toggle_part", id: id, part_id: partId });
        }

        if (act === "delpart") {
            var delId = Number(button.closest(".part").dataset.part);
            run("dp" + delId, { action: "delete_part", id: id, part_id: delId });
        }

        if (act === "addpart") {
            addPart(card, id);
        }

        if (act === "hook") {
            if (todo) { showHook(todo); }
        }

        if (act === "delete") {
            // Two taps: the first arms it, the second deletes
            if (deleteArm && deleteArm.button === button) {
                clearTimeout(deleteArm.timer);
                deleteArm = null;
                card.classList.add("leaving");
                setTimeout(function () { run("d" + id, { action: "delete", id: id }); }, reduceMotion ? 0 : 300);
            } else {
                if (deleteArm) { deleteArm.button.classList.remove("armed"); deleteArm.button.textContent = "🗑"; clearTimeout(deleteArm.timer); }
                button.classList.add("armed");
                button.textContent = "Sure?";
                deleteArm = {
                    button: button,
                    timer: setTimeout(function () {
                        button.classList.remove("armed");
                        button.textContent = "🗑";
                        deleteArm = null;
                    }, 2800)
                };
            }
        }
    });

    function addPart(card, id) {
        var input = card.querySelector(".part_input");
        if (!input) { return; }
        var title = input.value.trim();
        if (!title) { input.focus(); return; }
        run("ap" + id, { action: "add_part", id: id, title: title });
    }

    list.addEventListener("keydown", function (event) {
        if (event.key === "Enter" && event.target.classList.contains("part_input")) {
            event.preventDefault();
            var card = event.target.closest(".todo_card");
            addPart(card, Number(card.dataset.id));
        }
    });

    // Course/site progress slider
    list.addEventListener("input", function (event) {
        if (event.target.dataset && event.target.dataset.act === "slider") {
            event.target.nextElementSibling.textContent = event.target.value + "%";
        }
    });

    list.addEventListener("change", function (event) {
        var input = event.target;
        if (input.dataset && input.dataset.act === "slider") {
            var card = input.closest(".todo_card");
            var id = Number(card.dataset.id);
            run("s" + id, { action: "progress", id: id, percent: Number(input.value) });
        }
    });

    /* ---------------------------------------------------------------
       Connect dialog
    --------------------------------------------------------------- */
    var hookDialog = $("hookDialog");

    function showHook(todo) {
        $("hookName").textContent = todo.link.name || "this todo";
        $("hookUrl").value = todo.link.webhook || "";
        $("hookExample").textContent = 'curl -X POST "' + (todo.link.webhook || "") + '" \\\n  -H "Content-Type: application/json" \\\n  -d \'{"percent": 40}\'';
        $("hookCopy").textContent = "Copy";
        openDialog(hookDialog);
    }

    $("hookClose").addEventListener("click", function () { closeDialog(hookDialog); });
    $("hookCopy").addEventListener("click", function () {
        var field = $("hookUrl");
        field.select();
        var done = function () { $("hookCopy").textContent = "Copied!"; };
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(field.value).then(done, function () { document.execCommand("copy"); done(); });
        } else {
            document.execCommand("copy");
            done();
        }
    });

    /* ---------------------------------------------------------------
       New todo dialog
    --------------------------------------------------------------- */
    var todoDialog = $("todoDialog");
    var form = {
        title: $("tdTitle"), repeat: $("tdRepeat"), weekly: $("tdWeekly"), days: $("tdDays"),
        monthly: $("tdMonthly"), monthDay: $("tdMonthDay"), due: $("tdDue"), dueDate: $("tdDueDate"),
        partsField: $("tdPartsField"), parts: $("tdParts"), link: $("tdLink"),
        linkStreak: $("tdLinkStreak"), streakSelect: $("tdStreakSelect"), streakHint: $("tdStreakHint"),
        linkExternal: $("tdLinkExternal"), linkName: $("tdLinkName"), linkUrl: $("tdLinkUrl"),
        error: $("tdError"), save: $("tdSave")
    };
    var repeatValue = "none";
    var linkValue = "none";

    function pickPill(group, value) {
        Array.prototype.forEach.call(group.querySelectorAll(".pill"), function (pill) {
            var on = pill.dataset.value === value;
            pill.classList.toggle("active", on);
            pill.setAttribute("aria-checked", on ? "true" : "false");
        });
    }

    function syncForm() {
        form.weekly.hidden = repeatValue !== "weekly";
        form.monthly.hidden = repeatValue !== "monthly";
        form.due.hidden = repeatValue !== "none";
        form.linkStreak.hidden = linkValue !== "streak";
        form.linkExternal.hidden = linkValue !== "external";
        form.partsField.hidden = linkValue === "streak";
    }

    form.repeat.addEventListener("click", function (event) {
        var pill = event.target.closest(".pill");
        if (!pill) { return; }
        repeatValue = pill.dataset.value;
        pickPill(form.repeat, repeatValue);
        syncForm();
    });

    form.link.addEventListener("click", function (event) {
        var pill = event.target.closest(".pill");
        if (!pill) { return; }
        linkValue = pill.dataset.value;
        pickPill(form.link, linkValue);
        syncForm();
    });

    form.days.addEventListener("click", function (event) {
        var chip = event.target.closest(".day_chip");
        if (!chip) { return; }
        chip.setAttribute("aria-pressed", chip.getAttribute("aria-pressed") === "true" ? "false" : "true");
    });

    function addPartRow(value) {
        var row = document.createElement("li");
        row.innerHTML = '<input class="td_input td_part" maxlength="200" placeholder="Step" autocomplete="off" aria-label="Step">' +
            '<button type="button" class="pdel" aria-label="Remove step">×</button>';
        row.querySelector("input").value = value || "";
        form.parts.appendChild(row);
        return row.querySelector("input");
    }

    $("tdAddPart").addEventListener("click", function () { addPartRow("").focus(); });
    form.parts.addEventListener("click", function (event) {
        if (event.target.classList.contains("pdel")) { event.target.closest("li").remove(); }
    });
    form.parts.addEventListener("keydown", function (event) {
        if (event.key === "Enter" && event.target.classList.contains("td_part")) {
            event.preventDefault();
            addPartRow("").focus();
        }
    });

    function showError(message) {
        form.error.textContent = message;
        form.error.hidden = !message;
    }

    function openNewTodo() {
        form.title.value = "";
        form.dueDate.value = "";
        form.monthDay.value = new Date().getDate();
        form.linkName.value = "";
        form.linkUrl.value = "";
        form.parts.innerHTML = "";
        Array.prototype.forEach.call(form.days.querySelectorAll(".day_chip"), function (chip) { chip.setAttribute("aria-pressed", "false"); });
        repeatValue = "none";
        linkValue = "none";
        pickPill(form.repeat, repeatValue);
        pickPill(form.link, linkValue);

        form.streakSelect.innerHTML = "";
        if (state.streaks.length) {
            state.streaks.forEach(function (streak) {
                var option = document.createElement("option");
                option.value = streak.id;
                option.textContent = streak.name;
                form.streakSelect.appendChild(option);
            });
            form.streakSelect.disabled = false;
        } else {
            var none = document.createElement("option");
            none.textContent = "You don't have any streaks yet";
            form.streakSelect.appendChild(none);
            form.streakSelect.disabled = true;
        }

        showError("");
        syncForm();
        openDialog(todoDialog);
        form.title.focus();
    }

    $("newTodoBtn").addEventListener("click", openNewTodo);
    $("emptyNewBtn").addEventListener("click", openNewTodo);
    $("tdCancel").addEventListener("click", function () { closeDialog(todoDialog); });

    $("todoForm").addEventListener("submit", function (event) {
        event.preventDefault();
        showError("");

        var title = form.title.value.trim();
        if (!title) { showError("Give your todo a name."); form.title.focus(); return; }

        var payload = { action: "create", title: title, repeat: repeatValue, link: { type: linkValue } };

        if (repeatValue === "weekly") {
            payload.weekdays = Array.prototype.filter.call(form.days.querySelectorAll(".day_chip"), function (chip) {
                return chip.getAttribute("aria-pressed") === "true";
            }).map(function (chip) { return Number(chip.dataset.day); });
            if (!payload.weekdays.length) { showError("Pick at least one weekday."); return; }
        }
        if (repeatValue === "monthly") {
            payload.month_day = Number(form.monthDay.value);
            if (!(payload.month_day >= 1 && payload.month_day <= 31)) { showError("Pick a day of the month (1-31)."); return; }
        }
        if (repeatValue === "none" && form.dueDate.value) { payload.due = form.dueDate.value; }

        if (linkValue === "streak") {
            if (form.streakSelect.disabled) { showError("Create a streak first, or pick another connection."); return; }
            payload.link.streak_id = Number(form.streakSelect.value);
        } else {
            payload.parts = Array.prototype.map.call(form.parts.querySelectorAll(".td_part"), function (input) { return input.value.trim(); })
                .filter(Boolean);
        }
        if (linkValue === "external") {
            payload.link.name = form.linkName.value.trim();
            payload.link.url = form.linkUrl.value.trim();
        }

        form.save.disabled = true;
        api(payload).then(function (data) {
            form.save.disabled = false;
            if (!data) {
                return;
            }
            closeDialog(todoDialog);
            apply(data);
            var created = findTodo(data.created_id);
            if (created && created.link.type === "external") {
                setTimeout(function () { showHook(created); }, reduceMotion ? 0 : 450);
            }
        });
    });

    // Errors from the server show in the dialog as well as the toast
    var realToast = toast;
    toast = function (message) {
        if (todoDialog.open) { showError(message); }
        realToast(message);
    };

    /* ---------------------------------------------------------------
       First paint
    --------------------------------------------------------------- */
    renderHeader();
    renderChart();
    reconcile(false);
})();
