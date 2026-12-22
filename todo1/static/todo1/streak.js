/* Streak page behaviour: day editing, ratings, celebration. Plain JS, no dependencies
   (canvas-confetti is used for sparkle if it has loaded). */
(function () {
    "use strict";

    var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    var FACES = ["😖", "😕", "😐", "🙂", "🤩"];

    function $(id) { return document.getElementById(id); }

    function brightness(rating, min, max) {
        if (rating === null || rating === "" || isNaN(rating)) { return 0.65; }
        var span = max - min;
        if (span <= 0) { return 1; }
        var fraction = (Math.min(Math.max(rating, min), max) - min) / span;
        return 0.3 + 0.7 * fraction;
    }

    function swatchColor(b) {
        return "hsl(33 100% " + (20 + 30 * b).toFixed(1) + "%)";
    }

    function faceFor(rating, min, max) {
        if (rating === null || isNaN(rating)) { return "😐"; }
        var fraction = max > min ? (rating - min) / (max - min) : 1;
        return FACES[Math.round(fraction * (FACES.length - 1))];
    }

    function openDialog(dialog) {
        if (typeof dialog.showModal === "function") { dialog.showModal(); }
        else { dialog.setAttribute("open", ""); }
    }

    function closeDialog(dialog) {
        if (typeof dialog.close === "function") { dialog.close(); }
        else { dialog.removeAttribute("open"); }
    }

    /* ------------------------------------------------------------------
       Day dialog (click a calendar day, or "Increase" on a rated streak)
    ------------------------------------------------------------------ */
    var dayDialog = $("dayDialog");

    if (dayDialog) {
        var dayForm = $("dayForm");
        var els = {
            streakId: $("dayStreakId"), date: $("dayDate"), month: $("dayMonth"), year: $("dayYear"),
            completed: $("dayCompleted"), rating: $("dayRating"), rest: $("dayRest"), restHint: $("restHint"),
            comment: $("dayComment"), commentBlock: $("commentBlock"),
            title: $("dayTitle"), sub: $("daySub"), seg: $("daySeg"),
            block: $("rateBlock"), face: $("rateFace"), options: $("rateOptions"),
            slider: $("rateSlider"), low: $("rateLow"), high: $("rateHigh"), skip: $("rateSkip"),
            cancel: $("dayCancel"), save: $("daySave")
        };
        var defaultMonth = els.month.value;
        var defaultYear = els.year.value;
        var scale = { min: 1, max: 5, enabled: false };
        var selected = null;

        function setSelected(value) {
            selected = value;
            els.rating.value = value === null ? "" : String(value);
            els.face.textContent = faceFor(value, scale.min, scale.max);
            els.face.classList.remove("bump");
            void els.face.offsetWidth; // restart the little bounce
            els.face.classList.add("bump");

            Array.prototype.forEach.call(els.options.querySelectorAll(".rate_btn"), function (btn) {
                var on = value !== null && Number(btn.dataset.value) === value;
                btn.classList.toggle("selected", on);
                btn.setAttribute("aria-checked", on ? "true" : "false");
            });
            var big = els.options.querySelector(".rate_big");
            if (big) { big.textContent = value === null ? "–" : value; }
            if (value !== null) { els.slider.value = value; }
        }

        function buildScale() {
            els.options.innerHTML = "";
            var count = scale.max - scale.min + 1;
            els.low.textContent = scale.min;
            els.high.textContent = scale.max;

            if (count <= 11) {
                els.slider.hidden = true;
                for (var value = scale.min; value <= scale.max; value++) {
                    var btn = document.createElement("button");
                    btn.type = "button";
                    btn.className = "rate_btn";
                    btn.setAttribute("role", "radio");
                    btn.setAttribute("aria-checked", "false");
                    btn.dataset.value = value;
                    btn.textContent = value;
                    btn.style.setProperty("--tone", swatchColor(brightness(value, scale.min, scale.max)));
                    els.options.appendChild(btn);
                }
            } else {
                var big = document.createElement("div");
                big.className = "rate_big";
                els.options.appendChild(big);
                els.slider.hidden = false;
                els.slider.min = scale.min;
                els.slider.max = scale.max;
            }
        }

        els.options.addEventListener("click", function (event) {
            var btn = event.target.closest(".rate_btn");
            if (btn) { setSelected(Number(btn.dataset.value)); }
        });

        els.slider.addEventListener("input", function () { setSelected(Number(els.slider.value)); });
        els.skip.addEventListener("click", function () { setSelected(null); });

        // mode: "done", "rest" (score 0: keeps the streak, not counted) or "undone"
        function setMode(mode) {
            var done = mode !== "undone";
            var rest = mode === "rest";
            els.completed.value = done ? "1" : "0";
            if (els.rest) { els.rest.value = rest ? "1" : "0"; }
            Array.prototype.forEach.call(els.seg.querySelectorAll(".seg_btn"), function (btn) {
                var on = (btn.dataset.done === "1" && mode === "done") ||
                         (btn.dataset.done === "rest" && mode === "rest") ||
                         (btn.dataset.done === "0" && mode === "undone");
                btn.classList.toggle("active", on);
                btn.setAttribute("aria-pressed", on ? "true" : "false");
            });
            els.block.hidden = !(mode === "done" && scale.enabled);
            if (els.restHint) { els.restHint.hidden = !rest; }
            if (els.commentBlock) { els.commentBlock.hidden = !done; }
            els.save.textContent = done ? "Save" : "Remove day";
            els.save.classList.toggle("is-danger", !done);
        }
        function setDone(done) { setMode(done ? "done" : "undone"); }

        els.seg.addEventListener("click", function (event) {
            var btn = event.target.closest(".seg_btn");
            if (!btn) { return; }
            setMode(btn.dataset.done === "1" ? "done" : (btn.dataset.done === "rest" ? "rest" : "undone"));
        });

        els.cancel.addEventListener("click", function () { closeDialog(dayDialog); });

        function formatDate(iso) {
            var parts = iso.split("-");
            var d = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
            return d.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
        }

        function openDay(streakEl, opts) {
            scale = {
                enabled: streakEl.dataset.ratingEnabled === "1",
                min: Number(streakEl.dataset.ratingMin),
                max: Number(streakEl.dataset.ratingMax)
            };
            els.streakId.value = streakEl.dataset.streakId;
            els.date.value = opts.date;
            els.month.value = opts.today ? "" : defaultMonth;
            els.year.value = opts.today ? "" : defaultYear;
            els.sub.textContent = streakEl.dataset.streakName + " · " + formatDate(opts.date);

            els.title.textContent = opts.today ? "How did today go?" : "Change this day";
            els.seg.hidden = !!opts.today;
            if (els.comment) { els.comment.value = opts.comment || ""; }

            buildScale();
            var isRest = opts.rating === "0" || opts.rating === 0;
            setMode(isRest ? "rest" : "done");
            setSelected(isRest || opts.rating === "" || opts.rating === undefined || opts.rating === null ? null : Number(opts.rating));
            openDialog(dayDialog);
        }

        // Calendar days
        document.addEventListener("click", function (event) {
            var cell = event.target.closest(".calendar_day[data-date]");
            if (!cell || cell.classList.contains("is_future") || cell.classList.contains("empty")) { return; }
            var streakEl = cell.closest(".streak-container");
            if (!streakEl) { return; }
            openDay(streakEl, { date: cell.dataset.date, rating: cell.dataset.rating, comment: cell.dataset.comment });
        });

        document.addEventListener("keydown", function (event) {
            if (event.key !== "Enter" && event.key !== " ") { return; }
            var cell = event.target.closest && event.target.closest(".calendar_day[data-date]");
            if (cell && cell === event.target) {
                event.preventDefault();
                cell.click();
            }
        });

        // "Increase" on a streak that asks for a rating: ask first, then save.
        Array.prototype.forEach.call(document.querySelectorAll(".streak_increase_form"), function (form) {
            if (form.dataset.rating !== "1") { return; }
            form.addEventListener("submit", function (event) {
                event.preventDefault();
                var streakEl = form.closest(".streak-container");
                openDay(streakEl, { date: form.querySelector('input[name="date"]').value, today: true, rating: null });
            });
        });
    }

    /* ------------------------------------------------------------------
       Rating settings dialog
    ------------------------------------------------------------------ */
    var rsDialog = $("ratingSettingsDialog");

    if (rsDialog) {
        var rs = {
            id: $("rsStreakId"), sub: $("rsSub"), enabled: $("rsEnabled"),
            min: $("rsMin"), max: $("rsMax"), scale: $("rsScale"), form: $("ratingSettingsForm")
        };

        function syncScaleState() {
            rs.scale.classList.toggle("off", !rs.enabled.checked);
            rs.min.disabled = !rs.enabled.checked;
            rs.max.disabled = !rs.enabled.checked;
        }

        function checkScale() {
            var bad = rs.enabled.checked && !(Number(rs.max.value) > Number(rs.min.value));
            rs.max.setCustomValidity(bad ? "The highest rating must be bigger than the lowest." : "");
        }

        rs.enabled.addEventListener("change", function () { syncScaleState(); checkScale(); });
        rs.min.addEventListener("input", checkScale);
        rs.max.addEventListener("input", checkScale);
        $("rsCancel").addEventListener("click", function () { closeDialog(rsDialog); });

        Array.prototype.forEach.call(document.querySelectorAll(".js-rating-settings"), function (btn) {
            btn.addEventListener("click", function () {
                var streakEl = btn.closest(".streak-container");
                rs.id.value = streakEl.dataset.streakId;
                rs.sub.textContent = streakEl.dataset.streakName;
                rs.enabled.checked = streakEl.dataset.ratingEnabled === "1";
                rs.min.value = streakEl.dataset.ratingMin;
                rs.max.value = streakEl.dataset.ratingMax;
                syncScaleState();
                checkScale();
                openDialog(rsDialog);
            });
        });
    }

    /* ------------------------------------------------------------------
       Streak celebration overlay
    ------------------------------------------------------------------ */
    var overlay = $("streakFireOverlay");

    if (overlay) {
        var embers = $("fcEmbers");
        if (embers && !reduceMotion) {
            for (var i = 0; i < 26; i++) {
                var ember = document.createElement("i");
                ember.className = "fc_ember";
                ember.style.setProperty("--x", (Math.random() * 100).toFixed(1) + "%");
                ember.style.setProperty("--s", (3 + Math.random() * 7).toFixed(1) + "px");
                ember.style.setProperty("--d", (2.4 + Math.random() * 3).toFixed(2) + "s");
                ember.style.setProperty("--delay", (Math.random() * 3).toFixed(2) + "s");
                ember.style.setProperty("--drift", ((Math.random() - 0.5) * 120).toFixed(0) + "px");
                embers.appendChild(ember);
            }
        }

        document.body.classList.add("no-scroll");
        var cont = $("fcContinue");
        cont.focus({ preventScroll: true });

        if (typeof confetti === "function" && !reduceMotion) {
            var colors = ["#ff9600", "#ffc800", "#ff4b4b", "#ffffff", "#ff6a00"];
            window.setTimeout(function () {
                confetti({ particleCount: 90, spread: 75, startVelocity: 48, origin: { x: 0.5, y: 0.42 }, colors: colors });
            }, 1250);
            window.setTimeout(function () {
                confetti({ particleCount: 60, spread: 110, angle: 60, origin: { x: 0.1, y: 0.7 }, colors: colors });
                confetti({ particleCount: 60, spread: 110, angle: 120, origin: { x: 0.9, y: 0.7 }, colors: colors });
            }, 1500);
        }

        var dismissed = false;
        function dismiss() {
            if (dismissed) { return; }
            dismissed = true;
            overlay.classList.add("closing");
            document.body.classList.remove("no-scroll");
            window.setTimeout(function () {
                overlay.remove();
                var today = document.querySelector(".calendar_day.is_today.streak_day");
                if (today && !reduceMotion) { today.classList.add("day-pop"); }
            }, reduceMotion ? 0 : 350);
        }

        cont.addEventListener("click", dismiss);
        document.addEventListener("keydown", function (event) {
            if (event.key === "Escape") { dismiss(); }
        });
    }

    /* ------------------------------------------------------------------
       "New streak" page: preview of the rating scale
    ------------------------------------------------------------------ */
    var enabledBox = $("rating_enabled");

    if (enabledBox) {
        var minInput = $("rating_min");
        var maxInput = $("rating_max");
        var scaleRow = $("scaleRow");
        var preview = $("scalePreview");

        function renderPreview() {
            var min = parseInt(minInput.value, 10);
            var max = parseInt(maxInput.value, 10);
            scaleRow.classList.toggle("off", !enabledBox.checked);
            minInput.disabled = !enabledBox.checked;
            maxInput.disabled = !enabledBox.checked;
            preview.innerHTML = "";
            preview.hidden = !enabledBox.checked;

            var valid = !isNaN(min) && !isNaN(max) && max > min && min >= 0 && max <= 100;
            maxInput.setCustomValidity(enabledBox.checked && !valid ? "Pick two whole numbers (0-100) where the highest is bigger than the lowest." : "");
            if (!valid) { return; }

            var steps = Math.min(max - min + 1, 11);
            for (var s = 0; s < steps; s++) {
                var value = steps === max - min + 1 ? min + s : Math.round(min + (s * (max - min)) / (steps - 1));
                var chip = document.createElement("span");
                chip.className = "scale_chip";
                chip.style.setProperty("--tone", swatchColor(brightness(value, min, max)));
                chip.textContent = value;
                preview.appendChild(chip);
            }
        }

        enabledBox.addEventListener("change", renderPreview);
        minInput.addEventListener("input", renderPreview);
        maxInput.addEventListener("input", renderPreview);
        renderPreview();
    }
})();
