# EkPhone screens

Every screen from the working mock build (`npm run dev` in `frontend/`), at 390 px and 1280 px. Data is synthetic (Examples A, B and C from the design doc). A web version of this page is `screens/index.html`.

## One language across all screens

## Sign in

### Desktop

Pick a demo day, then a family, teacher or the coordinator.

![Desktop](screens/00-sign-in-desktop.png)

### Phone

Same screen, stacked.

![Phone](screens/01-sign-in-mobile.png)

## Parent: two steps, then wait

### Are these your children?

Confirm the children who share the phone.

![Are these your children?](screens/10-parent-step1-children.png)

### When is the phone busy?

Tap the times nobody can use it. Busy tiles turn dark with a no-entry icon.

![When is the phone busy?](screens/11-parent-step2-busy-times.png)

### You're all set

A summary of the answers. The page checks for the timetable every 30 seconds.

![You're all set](screens/12-parent-waiting.png)

## Teacher: teaching window

### Your teaching window

16:15 marked as "Can't teach". The footer counts what's left.

![Your teaching window](screens/20-teacher-window.png)

## Coordinator: compare, approve, publish

### Responses

Who has answered, and which earlier days fairness looks back at.

![Responses](screens/30-coord-responses.png)

### Compare timetables (Example A)

Original lets 2 of 6 lessons be joined. Optimized gets 6 of 6 by moving 4 lessons. Each moved block says where it came from, and a dashed outline marks its old time.

![Compare timetables (Example A)](screens/31-coord-compare-A.png)

### Compare with two families (Example B, history 2)

Phone lanes show who holds the phone. "Riya missed" marks a lesson lost to a busy phone. The fairness table flags children below their fair share.

![Compare with two families (Example B, history 2)](screens/35-coord-compare-B2.png)

### Inspecting Original

The 09:00 clash reads "Meera, also Kabir" in the grid. The card's verdict compares it with Optimized in plain words.

![Inspecting Original](screens/36-coord-compare-B2-original.png)

### Approve, then publish

Publishing asks for confirmation once, because it writes today's turns into the fairness history.

![Approve, then publish](screens/32-coord-publish-confirm.png)

### Published plan

Live for families and teachers, with a button to move to the next closure day.

![Published plan](screens/33-coord-published.png)

### Next closure day (Example C)

The 19 Jan plan is now part of the history. At the 09:00 clash Kabir is suggested over Meera because he had fewer turns before (6 of 8 against 7 of 8).

![Next closure day (Example C)](screens/38-coord-compare-C-next-day.png)

### Compare on a phone

Cards stack and the approve button spans the bottom bar.

![Compare on a phone](screens/37-coord-compare-mobile.png)

## After publishing: today, clashes, missed work

### Today (no clash)

The next lesson card names the child holding the phone and who gets it next.

![Today (no clash)](screens/13-parent-today-A.png)

### Today with a clash

Two lessons at 09:00. EkPhone suggests Kabir and says why, using only this family's history.

![Today with a clash](screens/14-parent-today-clash.png)

### Choose another child

The parent can override. Only their family sees it, and both lesson links keep working.

![Choose another child](screens/15-parent-choose-child.png)

### Teacher gets a request

"Ask for missed work" from a parent shows on the teacher's lesson.

![Teacher gets a request](screens/21-teacher-lessons-request.png)

### Teacher shares material

One tap shares the worksheet with everyone who asked.

![Teacher shares material](screens/22-teacher-lessons-shared.png)

### Missed work

The parent sees the shared material and opens it.

![Missed work](screens/16-parent-missed-work.png)

## Edge states

### Comparison failed

A solver timeout shows one banner with "Run again". Nothing half-finished is shown.

![Comparison failed](screens/39-coord-compare-error.png)
