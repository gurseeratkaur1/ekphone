"""Generate the benchmark roster or import the solver team's small SolveInput."""
from collections import Counter, defaultdict
from urllib.parse import urlsplit

from backend.domain import BLOCKS, POLICY, SLOTS, SUBJECTS, fields, require, valid_date, valid_id

IDS = {"SECTION": "sectionId", "HOUSEHOLD": "householdId", "CHILD": "childId",
       "TEACHER": "teacherId", "LESSON": "lessonId"}
# Pupils per section. Sibling households are fixed (551 children); single-child homes fill the rest.
CLASS_SIZE = 30
PUPILS = 25 * CLASS_SIZE
SINGLES = PUPILS - 551


def full(joined):
    require(valid_date(joined))
    sections = [f"{grade}{letter}" for grade in range(1, 6) for letter in "ABCDE"]
    pupils, sizes = [], Counter()

    def enroll(home, section):
        sizes[section] += 1
        pupils.append(dict(childId=f"C{len(pupils)+1:04}", householdId=f"H{home}",
                           sectionId=section, joinedOn=joined))

    # Cycle through the 25 sections before filling their remaining seats with singles.
    for home in range(1, 247):
        for _ in range(3 if home <= 43 else 2):
            enroll(home, sections[len(pupils) % 25])
    for home, section in enumerate(sections[:8], 247):
        enroll(home, section)
        enroll(home, section)
    home = 255
    for section in sections:
        while sizes[section] < CLASS_SIZE:
            enroll(home, section)
            home += 1

    teachers, lessons = [], []
    # Slots per letter in SUBJECTS order. Adjacent sections never share a slot and any three
    # adjacent sections cover all ten, so the reference timetable meets the 86-clash lower bound.
    pattern = {"A": ("S07", "S09", "S01", "S02"), "B": ("S10", "S04", "S05", "S08"),
               "C": ("S02", "S06", "S03", "S09"), "D": ("S04", "S08", "S07", "S01"),
               "E": ("S06", "S03", "S10", "S05")}
    for index, subject in enumerate(SUBJECTS):
        for grade in range(1, 6):
            teacher = f"T{index + 1}{grade}"
            teachers.append(dict(teacherId=teacher, subject=subject))
            for letter in "ABCDE":
                section = f"{grade}{letter}"
                lessons.append(dict(lessonId=f"L{section}_{index + 1}", teacherId=teacher,
                                    sectionId=section, subject=subject,
                                    originalSlot=pattern[letter][index]))
    return pupils, teachers, lessons


def small(source):
    require(source["schemaVersion"] == 1)
    pupils = [fields(p, "childId", "householdId", "sectionId", "joinedOn") for p in source["pupils"]]
    teachers = [fields(t, "teacherId", "subject") for t in source["teachers"]]
    lessons = [fields(l, "lessonId", "teacherId", "sectionId", "subject", "originalSlot")
               for l in source["lessons"]]
    return pupils, teachers, lessons


def validate(school, benchmark, host):
    for kind, key in IDS.items():
        keys = [row[key] for row in school[kind]]
        require(all(map(valid_id, keys)) and len(keys) == len(set(keys)))
    sections = {s["sectionId"] for s in school["SECTION"]}
    homes = {h["householdId"] for h in school["HOUSEHOLD"]}
    require(len(sections) == (25 if benchmark else 3))
    require(len(homes) == (254 + SINGLES if benchmark else 3))
    require(len(school["CHILD"]) == (PUPILS if benchmark else 6))
    siblings = defaultdict(list)
    counts = Counter()
    for c in school["CHILD"]:
        require(c["sectionId"] in sections and c["householdId"] in homes and valid_date(c["joinedOn"]))
        siblings[c["householdId"]].append(c["sectionId"])
        counts[c["sectionId"]] += 1
    require(set(siblings) == homes and set(counts) == sections)
    if benchmark:
        require(set(counts.values()) == {CLASS_SIZE})
        require(Counter((len(g), len(set(g))) for g in siblings.values()) ==
                {(1, 1): SINGLES, (2, 2): 203, (2, 1): 8, (3, 3): 43})

    teachers = {t["teacherId"]: t["subject"] for t in school["TEACHER"]}
    require(set(teachers.values()) == set(SUBJECTS))
    require(all(n in ((5, 6) if benchmark else (1,)) for n in Counter(teachers.values()).values()))
    assigned = set()
    occupied = defaultdict(set)
    rooms = defaultdict(list)
    for lesson in school["LESSON"]:
        section, subject = lesson["sectionId"], lesson["subject"]
        teacher, slot = lesson["teacherId"], lesson["originalSlot"]
        require(section in sections and slot in SLOTS and teachers.get(teacher) == subject)
        require(subject in SUBJECTS and (section, subject) not in assigned)
        assigned.add((section, subject))
        for owner in (("section", section), ("teacher", teacher)):
            require(slot not in occupied[owner])
            occupied[owner].add(slot)
        url = urlsplit(lesson["joinUrl"])
        require(url.scheme == "https" and url.hostname == host and url.netloc == host
                and not any(c.isspace() for c in lesson["joinUrl"]))
        rooms[lesson["joinUrl"]].append((section, teacher))
    # The solver moves lessons, so only a shared teacher or section rules out an overlap.
    for users in rooms.values():
        require(len({s for s, _ in users}) == 1 or len({t for _, t in users}) == 1)
    require(assigned == {(section, subject) for section in sections for subject in SUBJECTS})
    for teacher in teachers:
        slots = occupied["teacher", teacher]
        require(len(slots) in ((4, 5) if benchmark else (3,)))
        for half in (SLOTS[:5], SLOTS[5:]):
            consecutive = 0
            for slot in half:
                consecutive = consecutive + 1 if slot in slots else 0
                require(consecutive <= POLICY["maxConsecutive"])


def build(config, demo=None):
    dataset = config["datasetId"]
    require(valid_id(dataset))
    host = config["joinHost"]
    require(isinstance(host, str) and host and host.isascii() and
            all(c in "abcdefghijklmnopqrstuvwxyz0123456789.-" for c in host))
    benchmark = config["fixture"] == "full"
    require(benchmark or config["fixture"] == "small")
    children, teachers, lessons = full(config["joinedOn"]) if benchmark else small(demo)
    overrides = config.get("enrollment", {})
    require(set(overrides) <= {p["childId"] for p in children})
    for pupil in children:
        pupil["displayName"] = "Student " + pupil["childId"]
        pupil["joinedOn"] = overrides.get(pupil["childId"], pupil["joinedOn"])
    names = config.get("teacherNames", {})
    require(set(names) <= {t["teacherId"] for t in teachers})
    for teacher in teachers:
        tid = teacher["teacherId"]
        name = names.get(tid, "Teacher " + tid)
        require(isinstance(name, str) and name.strip())
        teacher["displayName"] = name.strip()
    links = config.get("joinUrls", {})
    require(set(links) <= {l["lessonId"] for l in lessons})
    for lesson in lessons:
        key = lesson["lessonId"]
        lesson["joinUrl"] = links.get(key, f"https://{host}/{key}")
    sections = []
    labels = config.get("sectionLabels", {})
    require(set(labels) <= {l["sectionId"] for l in lessons})
    for section in sorted({l["sectionId"] for l in lessons}):
        label = labels.get(section, section)
        require(len(label) == 2 and label[0] in "12345" and label[1] in "ABCDE")
        sections.append(dict(sectionId=section, grade=int(label[0]), letter=label[1]))
    require(len({(s["grade"], s["letter"]) for s in sections}) == len(sections))
    school = {
        "SETTINGS": dict(datasetId=dataset, timeZone="Asia/Kolkata", blocks=BLOCKS, policy=POLICY),
        "SECTION": sections, "TEACHER": teachers, "CHILD": children, "LESSON": lessons,
        "HOUSEHOLD": [{"householdId": h} for h in sorted({p["householdId"] for p in children})]}
    validate(school, benchmark, host)
    return school
