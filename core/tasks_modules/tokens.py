"""
Task Tokens & Classification Module (core/tasks_modules/tokens.py)
Handles parsing, formatting, recurrence calculation, priority extraction,
Todoist ID anchoring (<!-- tid:... -->), and direction classification.
"""
import datetime
import re

TID_PATTERN = re.compile(r"<!--\s*tid:([A-Za-z0-9_-]+)\s*-->")
SPHERE_PREFIX_RE = re.compile(r"^(\*\*[^*]+:\*\*|\*\*[^*]+\*\*\s*:)\s*")


def extract_todoist_id(line_or_text: str) -> str | None:
    """Extracts Todoist ID from <!-- tid:XXXXX --> comment."""
    if not line_or_text:
        return None

    m = TID_PATTERN.search(line_or_text)
    return m.group(1) if m else None


def strip_todoist_id(line_or_text: str) -> str:
    """Removes <!-- tid:XXXXX --> from line."""
    if not line_or_text:
        return ""
    return TID_PATTERN.sub("", line_or_text).strip()


def inject_todoist_id(line: str, tid: str | None) -> str:
    """Ensures a single <!-- tid:XXXXX --> tag at the end of the line."""
    if not line:
        return ""
    has_nl = line.endswith("\n")
    clean = strip_todoist_id(line.rstrip("\r\n"))
    if not tid:
        return f"{clean}\n" if has_nl else clean
    return f"{clean} <!-- tid:{tid} -->\n" if has_nl else f"{clean} <!-- tid:{tid} -->"


def strip_category_prefix(text: str) -> str:
    if not text:
        return ""
    main_spheres = r"(?:Работа|Здоровье|Бытовуха|Быт|Финансы|Саморазвитие|Учёба|Учеба|Прочее|Задачи недели|Регулярные задачи|Список регулярных задач|High Priority|Work|Study|Health|Home|Life|Growth|Self-Dev|Other|Weekly Tasks|Recurring Tasks)"
    sub_prefixes = r"(?:Разработка|Технологии|Обучение|Диплом|Вуз|E-com|WB|Wildberries|Kwork|Аналитика|Бизнес|Дни рождения|Аренда)"
    combined = rf"(?:{main_spheres}|{sub_prefixes})"

    cleaned = text
    while True:
        prev = cleaned
        cleaned = re.sub(
            rf"^(?:\*\*{combined}(?:\s*\([^)]*\))?:\*\*|(?:\*\*{combined}(?:\s*\([^)]*\))?\*\*|{combined}(?:\s*\([^)]*\))?)\s*:\s*)",
            "",
            cleaned,
            flags=re.IGNORECASE,
        ).strip()
        if cleaned == prev:
            break
    return cleaned


def _strip_metadata_tokens(text: str) -> str:
    text = re.sub(r"\(\s*⏰\s*[^)]+\)", "", text)
    text = re.sub(r"\(\s*⏳\s*\**\d{1,2}\.\d{1,2}(?:\.\d{4})?\**\s*\)", "", text)
    text = re.sub(r"\(\s*🔁\s*\**[^*)]+\**\s*\)", "", text)
    text = re.sub(r"⏳\s*\**\d{1,2}\.\d{1,2}(?:\.\d{4})?\**", "", text)
    text = re.sub(r"🔁\s*\**[^*)]+\**", "", text)
    text = re.sub(r"\*?\(\s*📱\s*с телефона\s*\)\*?", "", text)
    text = re.sub(r"\s*\(\s*⭐\s*[1-5]\s*\)", "", text)
    return text


def clean_task_display_text(task_text: str) -> str:
    if not task_text:
        return ""
    text = strip_todoist_id(task_text)
    text = re.sub(r"^\s*-\s*\[\s*[xX/]?\s*\]\s*", "", text)
    text = re.sub(r"^\s*\[\s*[xX/]?\s*\]\s*", "", text)
    text = _strip_metadata_tokens(text)
    text = re.sub(r"\(\s*(?:Выполнено|Completed|✅):\s*[^)]+\)", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", text)
    text = strip_category_prefix(text)
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    return text.strip()


def get_base_task_text(task_text: str) -> str:
    """Returns clean task text excluding metadata tags and direction prefix."""
    if not task_text:
        return ""
    text = strip_category_prefix(_strip_metadata_tokens(strip_todoist_id(task_text)))
    return text.strip()


def get_deadline_date(task_text: str) -> datetime.date | None:
    match = re.search(r"⏳\s*\**(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?\**", task_text)
    if match:
        try:
            day = int(match.group(1))
            month = int(match.group(2))
            year_val = match.group(3)
            if year_val:
                year = int(year_val)
                if year < 100:
                    year += 2000
            else:
                year = datetime.date.today().year
            return datetime.date(year, month, day)
        except Exception:
            pass
    return None



def get_task_sort_key(task_text: str) -> tuple:
    dt = get_deadline_date(task_text)
    if dt:
        return (0, dt)
    return (1, datetime.date.max)


def get_task_deadline_str(task_text: str) -> str:
    match = re.search(r"⏳\s*\**(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?\**", task_text)
    if match:
        day_str = f"{int(match.group(1)):02d}"
        month_str = f"{int(match.group(2)):02d}"
        year_val = match.group(3)
        if year_val:
            y_int = int(year_val)
            if y_int < 100:
                y_int += 2000
            if y_int != datetime.date.today().year:
                return f"{day_str}.{month_str}.{str(y_int)[-2:]}"
        return f"{day_str}.{month_str}"
    return ""


def get_task_recurrence_str(task_text: str) -> str:
    match = re.search(r"🔁\s*\**([^*)]+)\**", task_text)
    return f"🔁 {match.group(1).strip()}" if match else ""


def extract_task_time(task_text: str) -> str | None:
    if not task_text:
        return None

    match = re.search(r"\(⏰\s*(\d{2}:\d{2}(?:-\d{2}:\d{2})?)\s*\)", task_text)
    return match.group(1) if match else None


def extract_task_difficulty(task_text: str) -> int:
    if not task_text:
        return 1
    match = re.search(r"\(⭐\s*([1-5])\s*\)", task_text)
    return int(match.group(1)) if match else 1


def _is_matching_task_line(line: str, target_task_text: str) -> bool:
    """Matches a Markdown line to target task using Todoist ID first, then exact/clean display text."""
    line_clean = line.strip()
    if not (line_clean.startswith("- [ ]") or line_clean.startswith("- [/]") or line_clean.startswith("- []")):
        return False

    tid_line = extract_todoist_id(line_clean)
    tid_target = extract_todoist_id(target_task_text)
    if tid_line and tid_target:
        return tid_line == tid_target

    content_in_file = re.sub(r"^\s*-\s*\[\s*[xX/ ]?\s*\]\s*", "", line_clean).strip()
    target_clean = re.sub(r"^\s*-\s*\[\s*[xX/ ]?\s*\]\s*", "", target_task_text.strip()).strip()
    if content_in_file == target_clean:
        return True

    clean_file_disp = clean_task_display_text(content_in_file)
    clean_target_disp = clean_task_display_text(target_clean)
    if clean_file_disp and clean_target_disp and clean_file_disp == clean_target_disp:
        return True

    base_file = get_base_task_text(content_in_file)
    base_target = get_base_task_text(target_clean)
    return bool(base_file and base_target and base_file == base_target)


def classify_task_to_pillar(task_text: str) -> str:
    """Classifies a task string into one of the 6 canonical directions."""
    task_text = re.sub(r"^-\s*\[[xX/ ]\]\s*", "", (task_text or "").strip()).strip()

    sphere_map = {
        "работа": "Работа",
        "e-com": "Работа",
        "wildberries": "Работа",
        "kwork": "Работа",
        "поиск работы": "Работа",
        "учёба": "Учёба",
        "учеба": "Учёба",
        "диплом": "Учёба",
        "курс anthropic": "Учёба",
        "здоровье": "Здоровье",
        "медкомиссия": "Здоровье",
        "военкомат": "Здоровье",
        "быт": "Быт",
        "бытовуха": "Быт",
        "финансы": "Быт",
        "аренда": "Быт",
        "налоги": "Быт",
        "дни рождения": "Быт",
        "саморазвитие": "Саморазвитие",
        "разработка": "Саморазвитие",
        "технологии": "Саморазвитие",
        "аналитика": "Саморазвитие",
        "обучение": "Саморазвитие",
        "общее": "Прочее",
        "прочее": "Прочее",
        "личное": "Прочее",
        "задачи недели": "Прочее",
        "work": "Работа",
        "study": "Учёба",
        "health": "Здоровье",
        "home": "Быт",
        "life": "Быт",
        "growth": "Саморазвитие",
        "self-dev": "Саморазвитие",
        "selfdev": "Саморазвитие",
        "other": "Прочее",
        "general": "Прочее",
        "weekly tasks": "Прочее",
    }

    m_prefix = re.search(r"(?:\*\*)?([^*:\n]+?)(?::\*\*|\*\*:\s*|:\s*)", task_text)
    if m_prefix:
        prefix_sphere = m_prefix.group(1).strip().lower()
        base_prefix = re.sub(r"\s*\([^)]*\)", "", prefix_sphere).strip()
        if prefix_sphere in sphere_map:
            return sphere_map[prefix_sphere]
        if base_prefix in sphere_map:
            return sphere_map[base_prefix]

    for prefix, direction in sphere_map.items():
        pattern = rf"(?:\*\*{re.escape(prefix)}:\*\*|(?:\*\*{re.escape(prefix)}\*\*|{re.escape(prefix)})\s*:\s*)"
        if re.search(pattern, task_text, re.IGNORECASE):
            return direction

    try:
        from core.tasks_modules.storage import get_header_for_task
        cached_header = get_header_for_task(task_text).lower()
    except Exception:
        cached_header = "прочее"

    for prefix, direction in sphere_map.items():
        if prefix in cached_header:
            return direction

    return "Прочее"


def calculate_next_recurrence(task_text: str) -> tuple[datetime.date, str] | None:
    """Calculates next recurrence date from Russian or English recurrence tags."""
    today = datetime.date.today()
    current_deadline = get_deadline_date(task_text)
    base_date = max(current_deadline, today) if current_deadline else today

    rec_match = re.search(r"🔁\s*\**([^\)\*]+)\**", task_text, re.IGNORECASE)
    if not rec_match:
        return None


    pattern_str = re.sub(r"^[(\[]|[)\]]$", "", rec_match.group(1).strip().lower()).strip()

    if re.search(r"^(every\s*day|daily|каждый\s*день|ежедневно)$", pattern_str):
        next_date = today + datetime.timedelta(days=1)
        return next_date, next_date.strftime("%d.%m.%Y")

    m_xdays = re.search(r"(?:every|каждые?)\s*(\d+)\s*(?:days?|дн(?:я|ей)?)", pattern_str)
    if m_xdays:
        next_date = base_date + datetime.timedelta(days=max(1, int(m_xdays.group(1))))
        return next_date, next_date.strftime("%d.%m.%Y")

    if re.search(r"^(every\s*week|weekly|каждую\s*неделю|еженедельно)$", pattern_str):
        next_date = base_date + datetime.timedelta(days=7)
        return next_date, next_date.strftime("%d.%m.%Y")

    m_xweeks = re.search(r"(?:every|каждые?)\s*(\d+)\s*(?:weeks?|недел[иь])", pattern_str)
    if m_xweeks:
        next_date = base_date + datetime.timedelta(days=max(1, int(m_xweeks.group(1))) * 7)
        return next_date, next_date.strftime("%d.%m.%Y")

    if re.search(r"every\s*weekday|по\s*будням|будн", pattern_str):
        cur = today + datetime.timedelta(days=1)
        while cur.weekday() >= 5:
            cur += datetime.timedelta(days=1)
        return cur, cur.strftime("%d.%m.%Y")

    if re.search(r"every\s*weekend|по\s*выходным", pattern_str):
        cur = today + datetime.timedelta(days=1)
        while cur.weekday() < 5:
            cur += datetime.timedelta(days=1)
        return cur, cur.strftime("%d.%m.%Y")

    if re.search(r"^(every\s*month|monthly|каждый\s*месяц|ежемесячно|раз\s*в\s*месяц|помесячно)$", pattern_str):
        target_day = current_deadline.day if current_deadline else today.day
        year, month = today.year, today.month
        while True:
            month += 1
            if month > 12:
                month, year = 1, year + 1
            day_num = target_day
            while day_num > 0:
                try:
                    next_date = datetime.date(year, month, day_num)
                    break
                except ValueError:
                    day_num -= 1
            if next_date > today:
                return next_date, next_date.strftime("%d.%m.%Y")

    m_xmonths = re.search(r"(?:every|каждые?)\s*(\d+)\s*(?:months?|месяц(?:а|ев)?)", pattern_str)
    if m_xmonths:
        months_cnt = max(1, int(m_xmonths.group(1)))
        target_day = current_deadline.day if current_deadline else today.day
        year, month = base_date.year, base_date.month
        while True:
            total_months = (year * 12 + month - 1) + months_cnt
            year, month = total_months // 12, (total_months % 12) + 1
            day_num = target_day
            while day_num > 0:
                try:
                    next_date = datetime.date(year, month, day_num)
                    break
                except ValueError:
                    day_num -= 1
            if next_date > today:
                return next_date, next_date.strftime("%d.%m.%Y")

    m_nth = re.search(r"(?:every|каждое?)\s*(\d+)(?:th|st|nd|rd)?(?:\s*(?:число|числа))?", pattern_str)
    if m_nth:
        day_num = min(31, max(1, int(m_nth.group(1))))
        year, month = today.year, today.month
        while True:
            cand = None
            cand_day = day_num
            while cand_day > 0:
                try:
                    cand = datetime.date(year, month, cand_day)
                    break
                except ValueError:
                    cand_day -= 1
            if cand and cand > today:
                return cand, cand.strftime("%d.%m.%Y")
            month += 1
            if month > 12:
                month, year = 1, year + 1

    if re.search(r"^(every\s*year|yearly|каждый\s*год|ежегодно)$", pattern_str):
        target_day = current_deadline.day if current_deadline else today.day
        target_month = current_deadline.month if current_deadline else today.month
        year = today.year
        while True:
            year += 1
            day_num = target_day
            while day_num > 0:
                try:
                    next_date = datetime.date(year, target_month, day_num)
                    break
                except ValueError:
                    day_num -= 1
            if next_date > today:
                return next_date, next_date.strftime("%d.%m.%Y")

    months_map = {
        1: ["jan", "янв"], 2: ["feb", "фев"], 3: ["mar", "мар"], 4: ["apr", "апр"],
        5: ["may", "май", "мая"], 6: ["jun", "июн"], 7: ["jul", "июл"],
        8: ["aug", "авг"], 9: ["sep", "сен"], 10: ["oct", "окт"],
        11: ["nov", "ноя"], 12: ["dec", "дек"],
    }
    for m_idx, aliases in months_map.items():
        for alias in aliases:
            m_spec = re.search(r"(?:every|каждое?)\s*" + re.escape(alias) + r"[a-zа-я]*\s*(\d+)", pattern_str)
            if not m_spec:
                m_spec = re.search(r"(\d+)\s*" + re.escape(alias), pattern_str)
            if m_spec:
                day_num = min(31, max(1, int(m_spec.group(1))))
                year = today.year
                while True:
                    cand = None
                    cand_day = day_num
                    while cand_day > 0:
                        try:
                            cand = datetime.date(year, m_idx, cand_day)
                            break
                        except ValueError:
                            cand_day -= 1
                    if cand and cand > today:
                        return cand, cand.strftime("%d.%m.%Y")
                    year += 1

    day_map = {
        0: [r"\bmon\b", r"\bmonday\b", r"\bпн\b", r"\bпонедельник\w*\b"],
        1: [r"\btue\b", r"\btuesday\b", r"\bвт\b", r"\bвторник\w*\b"],
        2: [r"\bwed\b", r"\bwednesday\b", r"\bср\b", r"\bсред\w*\b"],
        3: [r"\bthu\b", r"\bthursday\b", r"\bчт\b", r"\bчетверг\w*\b"],
        4: [r"\bfri\b", r"\bfriday\b", r"\bпт\b", r"\bпятниц\w*\b"],
        5: [r"\bsat\b", r"\bsaturday\b", r"\bсб\b", r"\bсуббот\w*\b"],
        6: [r"\bsun\b", r"\bsunday\b", r"\bвс\b", r"\bвоскресень\w*\b"],
    }
    target_weekdays = []
    for wday_idx, alias_patterns in day_map.items():
        if any(re.search(pat, pattern_str, re.IGNORECASE) for pat in alias_patterns):
            target_weekdays.append(wday_idx)
    if target_weekdays:
        target_set = set(target_weekdays)
        for step in range(1, 8):
            cand = today + datetime.timedelta(days=step)
            if cand.weekday() in target_set:
                return cand, cand.strftime("%d.%m.%Y")

    return None


def strip_due_tags(text: str) -> str:
    """Strips all (⏳ ...), (🔁 ...), and unparenthesized ⏳ / 🔁 date/recurrence tags."""
    if not text:
        return ""
    cleaned = re.sub(r"\s*\(\s*[⏳🔁][^)]*\)", "", text)
    cleaned = re.sub(r"\s*[⏳🔁]\s*\**\d{1,2}\.\d{1,2}(?:\.\d{2,4})?\**", "", cleaned)
    return cleaned.strip()


def normalize_task_key(text: str) -> str:
    """Normalizes task text for collision-resistant O(1) dictionary lookups."""
    if not text:
        return ""
    cleaned = clean_task_display_text(text).lower()
    cleaned = re.sub(r'[\-_.:;,"\'`()]+', " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def is_duplicate_task_key(a: str, b: str) -> bool:
    """Fuzzy duplicate check between two task strings."""
    norm_a = normalize_task_key(a)
    norm_b = normalize_task_key(b)
    if not norm_a or not norm_b:
        return False
    if norm_a == norm_b:
        return True
    len_a, len_b = len(norm_a), len(norm_b)
    if min(len_a, len_b) >= 12:
        ratio = min(len_a, len_b) / max(len_a, len_b)
        if ratio >= 0.85 and (norm_a in norm_b or norm_b in norm_a):
            return True
    return False


def parse_iso_date(date_str: str) -> str | None:
    """Parses DD.MM or DD.MM.YYYY into YYYY-MM-DD."""
    if not date_str:
        return None
    parts = date_str.split(".")
    current_year = datetime.date.today().year
    if len(parts) == 2:
        return f"{current_year}-{parts[1].zfill(2)}-{parts[0].zfill(2)}"
    if len(parts) == 3:
        return f"{parts[2]}-{parts[1].zfill(2)}-{parts[0].zfill(2)}"
    return None


def parse_recurring_tag(task_content: str) -> str | None:
    """Extracts canonical recurrence expression from a task line."""
    m = re.search(r"🔁 \*\*(.+?)\*\*", task_content)
    return m.group(1).strip() if m else None


def parse_task_line(raw_line: str) -> dict:
    """Canonical Markdown task line parser shared across UI loaders and Todoist sync."""
    stripped = raw_line.strip()
    is_checked = stripped.startswith(("- [x]", "- [X]"))
    is_in_progress = stripped.startswith("- [/]")
    is_subtask = raw_line.startswith((" ", "\t")) and (
        stripped.startswith(("- [ ]", "- [/]", "- [x]", "- [X]", "- []"))
    )

    prefix_len = 0
    if stripped.startswith(("- [ ] ", "- [/] ", "- [x] ", "- [X] ")):
        prefix_len = 6
    elif stripped.startswith("- [] "):
        prefix_len = 5

    tid = extract_todoist_id(stripped)
    without_tid = strip_todoist_id(stripped[prefix_len:].strip() if prefix_len else stripped)
    is_phone = "*(📱 с телефона)*" in without_tid

    sphere_match = SPHERE_PREFIX_RE.match(without_tid)
    sphere_prefix = sphere_match.group(1).strip() if sphere_match else ""

    date_match = re.search(
        r"⏳\s*\*{0,2}\s*(\d{1,2}\.\d{1,2}(?:\.\d{4})?)\s*\*{0,2}",
        without_tid,
    )
    due_date = parse_iso_date(date_match.group(1)) if date_match else None
    recurring_due = parse_recurring_tag(without_tid)

    time_match = re.search(r"\(⏰\s*([^)]+)\)", without_tid)
    task_time = time_match.group(1).strip() if time_match else None

    p_match = re.search(r"\(⭐\s*([1-5])\s*\)", without_tid) or re.search(r"⭐\s*([1-5])", without_tid)
    priority = int(p_match.group(1)) if p_match else 1

    clean_name = clean_task_display_text(without_tid)

    return {
        "raw_line": raw_line,
        "stripped": stripped,
        "tid": tid,
        "sphere_prefix": sphere_prefix,
        "is_checked": is_checked,
        "is_in_progress": is_in_progress,
        "is_subtask": is_subtask,
        "content_full": without_tid,
        "name": clean_name,
        "norm_name": normalize_task_key(clean_name),
        "due_date": due_date,
        "task_time": task_time,
        "recurring_due": recurring_due,
        "priority": priority,
        "is_phone": is_phone,
    }
