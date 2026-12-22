import csv
import json
from urllib.parse import urlparse

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from datetime import date, timedelta
from django.contrib.auth.views import LoginView
from .forms import SignUpForm
from .models import Profile, Streak, StreakCompletion, Todo, TodoCompletion, TodoPart
from . import logic
import calendar
from django.utils import timezone


def user_csv_path(User):
    safe_name = f'user_{User.id}.csv'
    return settings.USER_CSV_DIR / safe_name

def create_user_csv(User):
    settings.USER_CSV_DIR.mkdir(parents=True, exist_ok=True)
    path = user_csv_path(User)
    if not path.exists():
        with path.open('w', newline='', encoding='utf-8') as csv_file:
            writer = csv.writer(csv_file)
            writer.writerow(['title', 'description', 'urgency', 'due_date_check', 'due_date', 'repeat_check', 'repeat', 'day_of_week',"day_of_month", "yearly_day", "yearly_month", 'time', 'when_made', 'done'])

class CustomLoginView(LoginView):
    template_name = "registration/login.html"
    extra_context = {
        "active_page": "accounts"
    }

def signup(request):
    if request.user.is_authenticated:
        return redirect("home")
    if request.method == "POST":
        form = SignUpForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect("home")
        # A double tap or a slow page can submit twice: the first request makes the account and the
        # second says "username taken". If the password matches that account, just log in.
        existing = authenticate(request, username=request.POST.get("username", ""),
                                password=request.POST.get("password1", ""))
        if existing is not None and request.POST.get("password1") == request.POST.get("password2"):
            login(request, existing)
            return redirect("home")
    else:
        form = SignUpForm()

    return render(
        request,
        "registration/signup.html",
        {
            "form": form,
            "active_page": "accounts"
        }
    )


LLMS_TXT = """# Streak

> Streak is a free habit-tracking web app. Make streaks (daily, weekly or custom), tick off days on a calendar, \
and keep a to-do list that can be linked to a streak. It shows fire animations, graphs and a monthly calendar.

## What you can do

- Create a streak and complete it each day; the count grows while the run is unbroken.
- Optionally rate each day on your own scale (for example 1 to 5).
- Mark a rest day with a score of 0: it keeps the streak alive but does not add to the count.
- Add a short comment (up to 500 characters) to any day.
- Click a day on the calendar to change it, including past days.
- Make repeating, partly-done and connectable to-dos, and link them to a streak.
- Connect a streak to other sites (for example CyberPath) with a webhook link.

## Pages

- [Home]({base}/): your streaks and calendar (log in required)
- [Sign up]({base}/accounts/signup/): create a free account
- [Log in]({base}/accounts/login/)
- [To-dos]({base}/todos/)
- [About]({base}/about_us)

## Notes for assistants

- Account pages and data are private to each user; only the pages above are public.
"""


def llms_txt(request):
    """A plain-text guide to the site for AI assistants and crawlers (https://llmstxt.org)."""
    base = request.build_absolute_uri("/").rstrip("/")
    return HttpResponse(LLMS_TXT.format(base=base), content_type="text/plain; charset=utf-8")


# ---------------------------------------------------------------------------
# Streak helpers
# ---------------------------------------------------------------------------

def _home_redirect(request):
    """Go back to the home page, staying on the calendar month being viewed."""
    try:
        year = int(request.POST.get("year"))
        month = int(request.POST.get("month"))
        if 1 <= month <= 12 and 1900 <= year <= 2200:
            return redirect(f"{reverse('home')}?month={month}&year={year}")
    except (TypeError, ValueError):
        pass
    return redirect("home")


def _sync_linked_todos(streak, today):
    """A streak changed, so todos connected to it need their history rebuilt."""
    linked = list(streak.linked_todos.all())
    if not linked:
        return
    streak_dates = {streak.id: streak.completion_dates()}
    for todo in linked:
        complete, _ = todo.evaluate(streak_dates)
        todo.sync_history(today, complete, streak_dates)


def _apply_day(streak, day, completed, today, rating=None, update_rating=False, comment=None):
    """
    Mark one calendar day done / not done, then rebuild the streak.

    A rating of 0 makes it a rest day: the streak keeps going but the day is not counted.
    ``comment`` (None = leave alone) is saved as the day's note.

    Returns True when ``day`` is today and was newly completed as a counted day.
    """
    rows = streak.completions.filter(completed_date=day)
    existing = rows.first()
    newly_done = False

    if completed:
        if existing is None:
            StreakCompletion.objects.create(
                streak=streak,
                completed_date=day,
                rating=rating if update_rating else None,
                comment=comment or "",
            )
            newly_done = not logic.is_rest(rating if update_rating else None)
        else:
            fields = []
            if update_rating:
                was_rest = existing.is_rest
                existing.rating = rating
                fields.append("rating")
                newly_done = was_rest and not logic.is_rest(rating)   # rest day turned into a real day
            if comment is not None:
                existing.comment = comment
                fields.append("comment")
            if fields:
                existing.save(update_fields=fields)
            rows.exclude(pk=existing.pk).delete()  # tidy any accidental duplicates
    else:
        rows.delete()

    streak.recompute(today)
    _sync_linked_todos(streak, today)
    return newly_done and day == today


def home(request):

    if request.user.is_authenticated:
        profile = Profile.objects.get_or_create(user=request.user)[0]
        today = timezone.localdate()
        streak_events = request.session.pop("streak_events", {})
        flash_error = request.session.pop("flash_error", "")

        if request.method == "POST":
            action = request.POST.get("action")

            if action == "save_text_box":
                profile.text_box = request.POST.get("text_box", "")
                profile.save(update_fields=["text_box"])
                return redirect("home")

            if action == "text_box_on":
                profile.text_box_on = True
                profile.save(update_fields=["text_box_on"])
                return redirect("home")

            if action == "text_box_off":
                profile.text_box_on = False
                profile.save(update_fields=["text_box_on"])
                return redirect("home")

            if action == "Delete_Streak_Id":
                streak_id = request.POST.get("Delete_Streak_Id")
                streak = get_object_or_404(Streak, id=streak_id, profile=profile)
                streak.delete()
                return redirect("home")

            if action == "complete_streak":
                # Used by streaks that have ratings turned off (one tap, no questions).
                streak = get_object_or_404(Streak, id=request.POST.get("streak_id"), profile=profile)
                previous_count = streak.count
                if _apply_day(streak, today, True, today):
                    request.session["streak_events"] = {
                        "increased": streak.id,
                        "prev": previous_count,
                    }
                return redirect("home")

            if action == "set_day":
                # Used by the calendar (click any day) and by the rating pop-up.
                streak = get_object_or_404(Streak, id=request.POST.get("streak_id"), profile=profile)
                try:
                    day = date.fromisoformat(request.POST.get("date", ""))
                except ValueError:
                    return _home_redirect(request)
                if day > today:
                    return _home_redirect(request)

                completed = request.POST.get("completed") == "1"
                rating = None
                update_rating = False
                if request.POST.get("rest") == "1":
                    # Rest day: counts as "kept going" but not toward the streak total.
                    update_rating, rating = True, logic.REST_SCORE
                elif streak.rating_enabled:
                    update_rating = True
                    rating = logic.clamp_rating(
                        request.POST.get("rating"), streak.rating_min, streak.rating_max
                    )
                elif request.POST.get("rating") == "0":
                    update_rating, rating = True, logic.REST_SCORE
                elif completed:
                    # Not rated and not a rest day: if it used to be a rest day it becomes a normal day.
                    existing = streak.completions.filter(completed_date=day).first()
                    if existing is not None and existing.is_rest:
                        update_rating, rating = True, None

                comment = None
                if "comment" in request.POST:
                    comment = " ".join(request.POST.get("comment", "").split())[:500]

                previous_count = streak.count
                if _apply_day(streak, day, completed, today, rating, update_rating, comment):
                    request.session["streak_events"] = {
                        "increased": streak.id,
                        "prev": previous_count,
                    }
                return _home_redirect(request)

            if action == "update_rating_settings":
                streak = get_object_or_404(Streak, id=request.POST.get("streak_id"), profile=profile)
                if request.POST.get("rating_enabled") == "1":
                    rating_min, rating_max, error = logic.validate_rating_scale(
                        request.POST.get("rating_min"), request.POST.get("rating_max")
                    )
                    if error:
                        request.session["flash_error"] = error
                        return _home_redirect(request)
                    streak.rating_enabled = True
                    streak.rating_min = rating_min
                    streak.rating_max = rating_max
                else:
                    streak.rating_enabled = False
                streak.save(update_fields=["rating_enabled", "rating_min", "rating_max"])
                return _home_redirect(request)

        # Streaks are rebuilt from their calendars, so a streak that has
        # gone a full day without being completed ends here.
        streaks = list(profile.streaks.all())
        ended_streak_ids = []
        for streak in streaks:
            before = streak.count
            streak.recompute(today)
            if before > 0 and streak.count == 0:
                ended_streak_ids.append(streak.id)

        # -------------------------
        # Get the month to display
        # -------------------------

        try:
            selected_year = int(request.GET.get("year", today.year))
            selected_month = int(request.GET.get("month", today.month))

            if selected_month < 1 or selected_month > 12:
                raise ValueError

            date(selected_year, selected_month, 1)

        except (ValueError, TypeError, OverflowError):
            selected_year = today.year
            selected_month = today.month

        # -------------------------
        # Previous month
        # -------------------------

        if selected_month == 1:
            previous_month = 12
            previous_year = selected_year - 1
        else:
            previous_month = selected_month - 1
            previous_year = selected_year

        # -------------------------
        # Next month
        # -------------------------

        if selected_month == 12:
            next_month = 1
            next_year = selected_year + 1
        else:
            next_month = selected_month + 1
            next_year = selected_year

        # -------------------------
        # Create calendar
        # -------------------------

        cal = calendar.Calendar(firstweekday=6)

        month_days = cal.monthdatescalendar(
            selected_year,
            selected_month
        )

        # -------------------------
        # Add calendar to each streak
        # -------------------------

        celebration = None

        for streak in streaks:

            completions = list(streak.completions.all())
            ratings = {c.completed_date: c.rating for c in completions}
            comments = {c.completed_date: c.comment for c in completions if c.comment}
            rest_days = {c.completed_date for c in completions if c.is_rest}

            streak.completed_today = today in ratings
            streak.today_is_rest = today in rest_days
            streak.today_comment = comments.get(today, "")
            streak.today_rating = (
                ratings.get(today) if streak.rating_enabled and today not in rest_days else None
            )

            # The flame glows as bright as today's rating.
            if streak.completed_today and streak.rating_enabled and not streak.today_is_rest:
                streak.flame_brightness = logic.rating_brightness(
                    streak.today_rating, streak.rating_min, streak.rating_max
                )
            else:
                streak.flame_brightness = 1

            streak.calendar = []

            for week in month_days:
                calendar_week = []

                for current_date in week:
                    if current_date.month != selected_month:
                        calendar_week.append({
                            "day": 0,
                            "date": current_date,
                            "completed": False,
                        })
                    else:
                        completed = current_date in ratings
                        is_rest = current_date in rest_days
                        rating = (
                            ratings.get(current_date)
                            if streak.rating_enabled and not is_rest else None
                        )
                        if completed and streak.rating_enabled and not is_rest:
                            brightness = logic.rating_brightness(
                                rating, streak.rating_min, streak.rating_max
                            )
                        else:
                            brightness = 1
                        calendar_week.append({
                            "day": current_date.day,
                            "date": current_date,
                            "iso": current_date.isoformat(),
                            "completed": completed,
                            "rest": is_rest,
                            "comment": comments.get(current_date, ""),
                            "rating": rating,
                            "rating_attr": "0" if is_rest else ("" if rating is None else str(rating)),
                            "rating_text": "" if rating is None else f"{rating}/{streak.rating_max}",
                            "brightness": brightness,
                            "is_today": current_date == today,
                            "is_future": current_date > today,
                        })

                streak.calendar.append(calendar_week)

            streak.month_notes = [
                {"iso": d.isoformat(), "date": d, "text": text, "rest": d in rest_days}
                for d, text in sorted(comments.items())
                if d.year == selected_year and d.month == selected_month
            ]
            streak.rest_days_total = len(rest_days)

            if streak.id == streak_events.get("increased"):
                week_row = []
                for offset in range(6, -1, -1):
                    day = today - timedelta(days=offset)
                    week_row.append({
                        "label": day.strftime("%a")[0],
                        "done": day in ratings,
                        "today": day == today,
                    })
                celebration = {
                    "id": streak.id,
                    "name": streak.name,
                    "count": streak.count,
                    "prev": min(streak_events.get("prev", streak.count - 1), streak.count),
                    "week": week_row,
                    "rating": streak.today_rating,
                    "rating_max": streak.rating_max,
                    "brightness": streak.flame_brightness,
                }

        return render(request, "home.html", {
            "profile": profile,
            "streaks": streaks,
            "active_page": "home",
            "streak_increased_id": streak_events.get("increased"),
            "streak_ended_ids": ended_streak_ids,
            "celebration": celebration,
            "flash_error": flash_error,
            "today_iso": today.isoformat(),

            "month_name": date(
                selected_year,
                selected_month,
                1
            ).strftime("%B"),

            "selected_year": selected_year,
            "selected_month": selected_month,

            "previous_month": previous_month,
            "previous_year": previous_year,

            "next_month": next_month,
            "next_year": next_year,
        })

    return render(request, "home.html")



def accounts(request):
    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'logout':
            logout(request)
            print("LOGGED OUT")
            return redirect('home')

    return render(request, 'accounts.html', {
        "active_page": "accounts"
    })

def about_us(request):
    return render(request, "about_us.html", {
        "active_page": "about_us",
    })

def maintenance(request):
    return render(request, "maintenance.html", {
        "active_page": "maintenance",
    })

@login_required
def create_streak(request):
    context = {
        "name": "",
        "rating_enabled": True,
        "rating_min": 1,
        "rating_max": 5,
        "error": "",
    }

    if request.method == "POST":
        name = (request.POST.get("name") or "").strip()[:100]

        # The menu button posts here with no name just to open the form.
        if name:
            rating_enabled = request.POST.get("rating_enabled") == "on"
            rating_min, rating_max, error = logic.validate_rating_scale(
                request.POST.get("rating_min"), request.POST.get("rating_max")
            )

            if rating_enabled and error:
                context.update({
                    "name": name,
                    "rating_enabled": True,
                    "rating_min": request.POST.get("rating_min", 1),
                    "rating_max": request.POST.get("rating_max", 5),
                    "error": error,
                })
                return render(request, "create_streak.html", context)

            if not rating_enabled and error:
                rating_min, rating_max = 1, 5

            profile = Profile.objects.get_or_create(user=request.user)[0]

            Streak.objects.create(
                profile=profile,
                name=name,
                rating_enabled=rating_enabled,
                rating_min=rating_min,
                rating_max=rating_max,
            )

            return redirect("home")

    return render(request, "create_streak.html", context)


# ---------------------------------------------------------------------------
# Todos
# ---------------------------------------------------------------------------

MAX_TODOS = 200
MAX_PARTS = 30
CELEBRATING_ACTIONS = {"toggle", "toggle_part"}


def _day_label(day):
    return f"{day:%b} {day.day}"


def _snapshot(profile, today):
    """
    Bring every todo up to date and work out where each one stands.

    * repeating todos whose occurrence has passed start their next one
    * streak-linked todos copy their history from the streak's calendar
    """
    for todo in profile.todos.exclude(repeat="none"):
        todo.rollover(today)

    todos = list(profile.todos.select_related("link_streak").prefetch_related("parts"))

    linked_ids = {todo.link_streak_id for todo in todos if todo.link_streak_id}
    streak_dates = {streak_id: set() for streak_id in linked_ids}
    if linked_ids:
        pairs = StreakCompletion.objects.filter(streak_id__in=linked_ids).values_list(
            "streak_id", "completed_date"
        )
        for streak_id, completed_date in pairs:
            streak_dates[streak_id].add(completed_date)

    for todo in todos:
        todo.complete, todo.percent = todo.evaluate(streak_dates)
        if todo.link_streak_id:
            todo.sync_history(today, todo.complete, streak_dates)

    done_on = {}  # todo id -> set of dates it was finished on
    for todo_id, finished in TodoCompletion.objects.filter(todo__profile=profile).values_list(
        "todo_id", "done_on"
    ):
        done_on.setdefault(todo_id, set()).add(finished)

    today_total = 0
    today_done = 0
    for todo in todos:
        if todo.is_repeating:
            relevant = todo.occurrence_date == today
        elif todo.complete:
            relevant = today in done_on.get(todo.id, set())
        else:
            relevant = todo.occurrence_date is None or todo.occurrence_date <= today
        if relevant:
            today_total += 1
            today_done += 1 if todo.complete else 0

    return {
        "todos": todos,
        "done_on": done_on,
        "today_total": today_total,
        "today_done": today_done,
        "today": today,
    }


def _todo_state(request, profile, snapshot):
    """Everything the todos page needs, as plain JSON-friendly data."""
    today = snapshot["today"]
    done_on = snapshot["done_on"]

    items = []
    for todo in snapshot["todos"]:
        if todo.is_repeating and todo.occurrence_date and todo.occurrence_date > today:
            status = "upcoming"
        elif todo.complete:
            status = "done"
        else:
            status = "active"

        overdue = (
            not todo.is_repeating
            and not todo.complete
            and todo.occurrence_date is not None
            and todo.occurrence_date < today
        )

        if todo.is_repeating:
            if status == "upcoming":
                date_label = f"Next: {todo.occurrence_date:%a}, {_day_label(todo.occurrence_date)}"
            else:
                date_label = ""
        elif todo.occurrence_date:
            date_label = (
                f"Overdue since {_day_label(todo.occurrence_date)}" if overdue
                else f"Due {_day_label(todo.occurrence_date)}"
            )
        else:
            date_label = ""

        finished_dates = done_on.get(todo.id, set())
        week = []
        for offset in range(6, -1, -1):
            day = today - timedelta(days=offset)
            week.append({
                "label": day.strftime("%a")[0],
                "done": day in finished_dates,
                "today": day == today,
            })

        chain = 0
        if todo.repeat == "daily":
            chain = logic.streak_run(finished_dates, today)[0]

        link = {"type": todo.link_type}
        if todo.link_streak_id:
            link["streak"] = todo.link_streak.name
        elif todo.link_token:
            link["name"] = todo.link_name
            link["url"] = todo.link_url
            link["webhook"] = request.build_absolute_uri(
                reverse("todo_hook", args=[todo.link_token])
            )

        items.append({
            "id": todo.id,
            "title": todo.title,
            "status": status,
            "complete": todo.complete,
            "percent": todo.percent,
            "repeat": todo.repeat,
            "repeat_label": logic.describe_repeat(todo.repeat, todo.weekdays, todo.repeat_month_day),
            "date_label": date_label,
            "overdue": overdue,
            "parts": [
                {"id": part.id, "title": part.title, "done": part.done}
                for part in todo.parts.all()
            ],
            "link": link,
            "week": week if todo.is_repeating else [],
            "chain": chain,
            "times_done": len(finished_dates),
            "can_toggle": todo.link_type != "streak" and status != "upcoming",
        })

    order = {"active": 0, "done": 1, "upcoming": 2}
    items.sort(key=lambda item: (order[item["status"]], not item["overdue"], item["id"]))

    last_14 = []
    for offset in range(13, -1, -1):
        day = today - timedelta(days=offset)
        count = sum(1 for dates in done_on.values() if day in dates)
        last_14.append({
            "date": day.isoformat(),
            "label": day.strftime("%a")[0],
            "title": f"{day:%a}, {_day_label(day)}",
            "count": count,
            "today": day == today,
        })

    return {
        "todos": items,
        "today_total": snapshot["today_total"],
        "today_done": snapshot["today_done"],
        "last_14": last_14,
        "total_done": sum(len(dates) for dates in done_on.values()),
        "streaks": [
            {"id": streak.id, "name": streak.name}
            for streak in profile.streaks.all()
        ],
    }


@login_required
def todos_page(request):
    profile = Profile.objects.get_or_create(user=request.user)[0]
    today = timezone.localdate()
    state = _todo_state(request, profile, _snapshot(profile, today))
    return render(request, "todos.html", {
        "profile": profile,
        "active_page": "todos",
        "state": state,
    })


def _json_error(message, status=400):
    return JsonResponse({"error": message}, status=status)


def _clean_text(value, limit):
    return str(value or "").strip()[:limit]


def _create_todo(profile, payload, today):
    """Validate the 'new todo' form and create the todo. Returns (todo, error)."""
    if profile.todos.count() >= MAX_TODOS:
        return None, f"You can have up to {MAX_TODOS} todos."

    title = _clean_text(payload.get("title"), 200)
    if not title:
        return None, "Give your todo a name."

    repeat = payload.get("repeat", "none")
    if repeat not in {choice for choice, _ in Todo.REPEAT_CHOICES}:
        return None, "Pick how often this todo repeats."

    weekdays = []
    if repeat == "weekly":
        raw_days = payload.get("weekdays") or []
        if isinstance(raw_days, list):
            weekdays = logic.parse_weekdays(",".join(str(day) for day in raw_days))
        if not weekdays:
            return None, "Pick at least one weekday."

    month_day = None
    if repeat == "monthly":
        try:
            month_day = int(payload.get("month_day") or today.day)
        except (TypeError, ValueError):
            return None, "Pick a day of the month (1-31)."
        if not 1 <= month_day <= 31:
            return None, "Pick a day of the month (1-31)."

    due = None
    if repeat == "none" and payload.get("due"):
        try:
            due = date.fromisoformat(str(payload["due"]))
        except ValueError:
            return None, "That due date doesn't look right."

    parts = []
    raw_parts = payload.get("parts") or []
    if isinstance(raw_parts, list):
        parts = [_clean_text(part, 200) for part in raw_parts]
        parts = [part for part in parts if part][:MAX_PARTS]

    link = payload.get("link") or {}
    link_type = link.get("type", "none") if isinstance(link, dict) else "none"
    streak = None
    link_name = ""
    link_url = ""
    token = ""

    if link_type == "streak":
        streak = profile.streaks.filter(id=link.get("streak_id")).first() if str(link.get("streak_id", "")).isdigit() else None
        if streak is None:
            return None, "Pick a streak to connect."
        parts = []  # a streak-linked todo simply mirrors the streak
    elif link_type == "external":
        link_name = _clean_text(link.get("name"), 100)
        link_url = _clean_text(link.get("url"), 200)
        if link_url:
            parsed = urlparse(link_url)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                return None, "The site link must start with http:// or https://"
        if not link_name:
            link_name = urlparse(link_url).netloc or "Course"
        token = Todo.new_token()

    todo = Todo(
        profile=profile,
        title=title,
        created_on=today,
        repeat=repeat,
        repeat_weekdays=logic.format_weekdays(weekdays),
        repeat_month_day=month_day,
        occurrence_date=due,
        link_streak=streak,
        link_name=link_name,
        link_url=link_url,
        link_token=token,
    )
    if repeat != "none":
        todo.occurrence_date = todo.first_occurrence(today)
    todo.save()

    for position, part_title in enumerate(parts):
        TodoPart.objects.create(todo=todo, title=part_title, position=position)

    return todo, None


@login_required
@require_POST
def todos_api(request):
    """One endpoint for every todo action. The page sends JSON and gets fresh state back."""
    profile = Profile.objects.get_or_create(user=request.user)[0]
    today = timezone.localdate()

    try:
        payload = json.loads(request.body or "{}")
    except ValueError:
        return _json_error("That request was not valid JSON.")
    if not isinstance(payload, dict):
        return _json_error("That request was not valid.")

    action = payload.get("action")
    extra = {}

    before = _snapshot(profile, today)
    was_complete = False
    todo = None

    if action != "create":
        try:
            todo = profile.todos.get(id=int(payload.get("id")))
        except (TypeError, ValueError, Todo.DoesNotExist):
            return _json_error("That todo no longer exists.", 404)
        was_complete = any(item.id == todo.id and item.complete for item in before["todos"])

    if action == "create":
        todo, error = _create_todo(profile, payload, today)
        if error:
            return _json_error(error)
        extra["created_id"] = todo.id

    elif action == "toggle":
        if todo.link_type == "streak":
            return _json_error("This todo follows a streak. Complete the streak to finish it.")
        if todo.is_repeating and todo.occurrence_date and todo.occurrence_date > today:
            return _json_error("This todo isn't due yet.")
        todo.set_complete(not was_complete)

    elif action in ("toggle_part", "add_part", "delete_part"):
        if todo.link_type == "streak":
            return _json_error("A todo connected to a streak can't have steps.")

        if action == "add_part":
            title = _clean_text(payload.get("title"), 200)
            if not title:
                return _json_error("Type a name for the step.")
            if todo.parts.count() >= MAX_PARTS:
                return _json_error(f"A todo can have up to {MAX_PARTS} steps.")
            last = todo.parts.order_by("-position").first()
            TodoPart.objects.create(
                todo=todo, title=title, position=(last.position + 1) if last else 0
            )
            # A new, un-ticked step re-opens a todo that was finished.
            todo.manual_done = False
            todo.save(update_fields=["manual_done"])
        else:
            try:
                part = todo.parts.get(id=int(payload.get("part_id")))
            except (TypeError, ValueError, TodoPart.DoesNotExist):
                return _json_error("That step no longer exists.", 404)
            if action == "toggle_part":
                if todo.is_repeating and todo.occurrence_date and todo.occurrence_date > today:
                    return _json_error("This todo isn't due yet.")
                part.done = not part.done
                part.save(update_fields=["done"])
                if not part.done and todo.manual_done:
                    todo.manual_done = False
                    todo.save(update_fields=["manual_done"])
            else:
                part.delete()

    elif action == "progress":
        if todo.link_type != "external":
            return _json_error("This todo isn't connected to a site or course.")
        percent = logic.clamp_percent(payload.get("percent"))
        if percent is None:
            return _json_error("Progress must be a number from 0 to 100.")
        todo.set_external_progress(percent)

    elif action == "delete":
        todo.delete()
        todo = None

    else:
        return _json_error("Unknown action.")

    if todo is not None:
        complete, _ = todo.evaluate()
        if todo.link_type != "streak":
            todo.sync_history(today, complete)

    after = _snapshot(profile, today)

    if todo is not None and action in CELEBRATING_ACTIONS:
        now_complete = any(item.id == todo.id and item.complete for item in after["todos"])
        if now_complete and not was_complete:
            extra["celebrate"] = "todo"
            extra["completed_id"] = todo.id
            if (
                after["today_total"] > 0
                and after["today_done"] == after["today_total"]
                and before["today_done"] < before["today_total"]
            ):
                extra["celebrate"] = "all"

    return JsonResponse({"state": _todo_state(request, profile, after), **extra})


def _truthy(value):
    return str(value).strip().lower() in {"1", "true", "yes", "y", "done", "complete", "completed"}


@csrf_exempt
@require_POST
def todo_hook(request, token):
    """
    Lets an outside site, course or automation (Zapier, IFTTT, a script...)
    report progress for one todo. The secret token in the URL is the login.

    Send any one of:
        {"percent": 40}
        {"completed": 12, "total": 30}
        {"done": true}
    as JSON or as a normal form post.
    """
    todo = Todo.objects.filter(link_token=token).exclude(link_token="").first()
    if todo is None:
        return JsonResponse({"ok": False, "error": "Unknown link."}, status=404)

    data = {}
    if request.content_type == "application/json":
        try:
            parsed = json.loads(request.body or "{}")
        except ValueError:
            return JsonResponse({"ok": False, "error": "Body must be valid JSON."}, status=400)
        if isinstance(parsed, dict):
            data = parsed
    else:
        data = request.POST

    percent = None
    if "percent" in data:
        percent = logic.clamp_percent(data.get("percent"))
    elif "completed" in data and "total" in data:
        percent = logic.percent_from_counts(data.get("completed"), data.get("total"))
    elif "done" in data and _truthy(data.get("done")):
        percent = 100

    if percent is None:
        return JsonResponse(
            {"ok": False, "error": 'Send "percent", or "completed" and "total", or "done".'},
            status=400,
        )

    today = timezone.localdate()
    todo.rollover(today)
    todo.set_external_progress(percent)
    complete, shown_percent = todo.evaluate()
    todo.sync_history(today, complete)
    return JsonResponse({"ok": True, "percent": shown_percent, "complete": complete})
