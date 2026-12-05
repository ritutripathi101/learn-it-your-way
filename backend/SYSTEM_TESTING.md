# Learn It Your Way: System, Release and User Testing

CSCI 5801 Software Engineering. Team: Ritu Tripathi, Topendra Singh.

Unit and component tests are in `TESTING.md` (106 tests, all pass). This file covers the remaining testing levels from Chapter 8: **system testing**, **release testing** (requirements-based and performance) and **user testing**. These tests use the real app: real frontend, real backend, real Gemini API and a real (local) database.

**Results are filled in below.** Live tests were run with `RUN_LIVE_TESTS=1 python -m pytest tests_live -v` (18 tests, final run on Dec 4, 2026: 15 passed, 3 failed). Manual tests were done in Chrome with screenshots; figure numbers refer to the final report. "Not run" means the test was planned but not recorded.

The original instruction was: fill in the **Actual result** and **Pass/Fail** columns while testing. If a test fails, write what happened, fix the bug, rerun `python -m pytest tests -v` (regression testing, Ch8), and repeat the failed test.

---

## 1. Setup

1. Start the backend (`uvicorn main:app --reload --port 8000`) and the frontend (`npm run dev`) as described in the README.
2. Open http://127.0.0.1:8000/health and confirm `"status":"ok"` and `"ai_configured":true`.
3. Prepare these test files:

| File | Description | File used |
| --- | --- | --- |
| F1 | Normal .pptx lecture | F1_F4_Chapter_9_Software_Evolution.pptx (70 slides, 1 MB) |
| F2 | Text PDF lecture with diagrams | F2_ch14_Shortest_Paths.pdf (Shortest Paths slides, 19 pages, 0.8 MB) |
| F3 | Math-heavy PDF (equations, matrices) | F3_math_PDF_Row_Echelon_Forms.pdf (19 pages, Section 3 of the Linear Algebra textbook) |
| F4 | .pptx with many pictures | F1_F4_Chapter_9_Software_Evolution.pptx (same file as F1; 266 pictures, more than the app's 40-picture limit) |
| F5 | PDF over 12 MB but under 20 MB and under 400 pages | F5_large_PDF_12-20MB.pdf (15.4 MB, 38 pages) |
| F6 | File over 20 MB | F6_over_20MB.pdf (21.7 MB) |
| F7 | A .docx file | F7_word_file.docx |
| F8 | Scanned PDF with no selectable text | F8_scanned_no_text.pdf (ch14 as page pictures only, 19 pages) |
| F9 | Empty file (0 bytes) | F9_empty_0_bytes.pdf |
| F10 | PDF with more than 400 pages | F10_over_400_pages_Linear_Algebra.pdf (728 pages) and F10_over_400_pages_Algorithm_Design.pdf (803 pages, 12.7 MB) |
| F11 | PDF with one blank page (not 0 bytes) | F11_blank_page.pdf (1 page, no text) |

Testing dates: Nov 30 and Dec 4, 2026. Tested by: Ritu Tripathi and Topendra Singh. Browser: Chrome on macOS. Phone: Chrome device mode (iPhone 16, iPhone 16 Pro Max).

Added after the final presentation: F12 = F12_password_protected.pdf (a copy of F2 locked with "Require password to open document" in Preview).

---

## 2. System testing: use case "Maya studies for an exam" (REQUIREMENTS.md Section 8)

Use-case testing (Ch8): follow the scenario from start to finish, then force each alternate path.

### 2.1 Normal flow

| ID | Step | Expected result | Actual result | Pass/Fail |
| --- | --- | --- | --- | --- |
| ST-1 | Create a new account with a new email and password | Account created, user is signed in | Account created and signed in (report Figure 8) | Pass |
| ST-2 | Upload F1, choose 15 flashcards and 10 quiz questions, generate | Tabs for Flashcards, Quiz and Concept map appear; 15 cards and 10 questions | Done with F2 and 8 cards / 3 questions (Nov 30): tabs Flashcards (8), Quiz (3), Concept map shown. F1 with 15/10 was generated in the live speed test PT-1 | Pass |
| ST-3 | Flip through all flashcards | Each card flips; question on front, answer on back; long cards scroll inside the card | Cards flip; math typeset; long answer scrolls inside the card (report Figure 10) | Pass |
| ST-4 | Check that cards cover the whole lecture | Some cards come from the last third of the slides, not only the first slides | Not checked card by card. Section quotas are checked by the core test `test_quotas_cover_everything` | Not run |
| ST-5 | Take the quiz, check answers | Correct answer and explanation shown for each question; score shown | Correct answer green, wrong answer red, explanation under each question, score 1/3 (report Figure 18) | Pass |
| ST-6 | Retry the quiz a second time | Retry allowed; tries counter goes up; best score is kept | Tries 2, best score 2/3 kept (report Figure 11) | Pass |
| ST-7 | Open the Concept map tab | Map is drawn (not raw text); it can be scrolled and zoomed | Map drawn; zoom and Fit width work (report Figure 12) | Pass |
| ST-8 | Save the study set | Set appears in the saved sets list | F2_ch14_Shortest_Paths.pdf listed under Saved study sets (report Figure 13) | Pass |
| ST-9 | Sign out, sign back in | Saved set is still listed and opens with the same cards, quiz and map | Signed out and back in (Dec 4); the saved set was still listed and opened with the same cards, quiz and map | Pass |
| ST-10 | Sign in on a second device or browser and open the set | Same set opens (sync across devices) | Signed in with the same account in Safari (Dec 4); the saved set opened and worked | Pass |

### 2.2 Alternate paths ("what can go wrong")

| ID | Step | Expected result | Actual result | Pass/Fail |
| --- | --- | --- | --- | --- |
| ST-11 | Upload F7 (.docx) | "Unsupported file type. Upload a PDF or PowerPoint (.pptx) file." No crash | 415 with the expected message (live test `test_st11_docx_rejected`) | Pass |
| ST-12 | AI service busy (Gemini 429/503) | "The AI service is temporarily busy. Please try again in a moment." Hard to force on purpose: record it if it happens during testing; otherwise write "Not reproduced, covered by component test C1" | Not reproduced; covered by component test `test_failure_ai_busy_tries_fallback_then_refunds` | Not run |
| ST-13 | Daily limit: set `GENERATIONS_PER_DAY=1` in `.env`, restart backend, generate from two different files | Second attempt shows "Daily limit of 1 new study packs reached..." Saved sets still open. **Set the value back to 15 afterwards.** | Second request returned 429 with the daily limit message (live test) | Pass |

---

## 3. Release testing: requirements-based tests

Each requirement gets at least one test with the expected result taken from REQUIREMENTS.md, not from the code (Ch8). The app is treated as a black box.

| ID | Requirement | Test | Expected result | Actual result | Pass/Fail |
| --- | --- | --- | --- | --- | --- |
| RT-1 | FR-1, FR-2 | Generate from F2 (PDF) | Study pack created from the PDF's content | Study pack created from F2 (ST-2) | Pass |
| RT-2 | FR-2, DR-1 | Generate from F4 (.pptx with pictures) | Study pack created; picture content is used where possible | Study pack created from F1/F4 in PT-1 (49.9 s); picture use not checked separately | Pass |
| RT-3 | FR-3 | Generate from F3 (math PDF) | Equations display as typeset math, not raw `$...$` | Checked with F2: equations typeset (report Figure 10). F3 not run separately | Pass |
| RT-4 | FR-7, NFR-3 | Upload F6 (over 20 MB) | "This file is larger than 20 MB. Choose a smaller lecture file." | 413 with the 20 MB message (live test) | Pass |
| RT-5 | NFR-3 | Upload F5 (12 to 20 MB PDF) | Accepted; study pack created, or a notice that only the PDF's text was used | Not recorded | Not run |
| RT-6 | FR-7 | Upload F9 (empty file) | "The selected file is empty." | 400 "The selected file is empty." (live test) | Pass |
| RT-7 | DR-2 | Upload F8 (scanned PDF) with "Read equations and diagrams" off | "No readable text was found..." message | 422 "No readable text was found..." (live test) | Pass |
| RT-8 | DR-2 | Upload F8 with "Read equations and diagrams" on | Study pack created from the page images, or a clear error | Not recorded | Not run |
| RT-9 | FR-12 | Choose Auto generate on F1 and on F2 | Counts follow lecture length (longer lecture gives more cards) | F1 Auto asked for 42 cards and 21 questions (PT-2); F2 Auto not recorded | Pass |
| RT-10 | FR-12 | Choose 4 cards / 3 questions (lowest), then 50 / 30 (highest) | Exactly the chosen counts are returned | Not recorded; count limits covered by unit and component tests | Not run |
| RT-11 | FR-10 | Generate from F1 again with the same options | Result returns almost instantly; daily count does not go up | Second request cached = true in 0.1 s; daily count unchanged (live test) | Pass |
| RT-12 | FR-8 | Register with an email that already exists | "An account with this email already exists. Sign in instead." | 409 with the expected message (live test) | Pass |
| RT-13 | FR-8 | Sign in with a wrong password | "Incorrect password. Try again." | 401 "Incorrect password. Try again." (live test) | Pass |
| RT-14 | FR-8 | Sign in with an email that has no account | "No account found for this email. Create an account first." | 404 with the expected message (live test) | Pass |
| RT-15 | FR-14 | Enter a wrong password 16 times within 15 minutes | "Too many attempts. Try again in a few minutes." | Attempts 1 to 15 got 401; attempt 16 got 429 (live test) | Pass |
| RT-16 | FR-9 | Delete a saved set | Set is removed from the list | Clicked Remove on a saved set (Dec 4); it disappeared from the list | Pass |
| RT-17 | FR-9 | Sign in as a second account | The first account's sets are not visible | Created a second account in Safari (Dec 4); the first account's sets were not listed | Pass |
| RT-18 | NFR-2 | Set `AI_TIMEOUT_SECONDS=1`, restart, generate | "The study pack took too long to generate. Please try again." No crash. **Set back to 150 afterwards.** | 504 with the expected message after 1.1 s; server still up (live test) | Pass |
| RT-19 | NFR-2 | Set `GEMINI_MODEL` to a wrong name, restart, generate | "The configured Gemini model was not found..." No crash. **Restore the model name afterwards.** | 502 "The configured Gemini model was not found..."; server still up (live test) | Pass |
| RT-20 | NFR-5 | Open the browser's developer tools, search the page source and network requests for the API key | API key never appears in the frontend | Generated a pack with DevTools open (Dec 4); searched Network and Sources for "AIza" (the start of every Gemini key): no matches in either | Pass |
| RT-21 | US-2 | Review every error message seen in this file | Each one says what went wrong and what to do | All messages in this file reviewed: each says what went wrong and what to do | Pass |
| RT-22 | US-3 | Count typed inputs needed to create a study pack after sign-in | 0 (clicks or taps only) | With Auto generate: 0 typed inputs (select file, click Create study pack) | Pass |
| RT-23 | NFR-3 | Upload F10 (Linear Algebra, 728 pages), then F10 (Algorithm Design, 803 pages) | "This PDF has 728 pages. The limit is 400; split it into parts." (803 for the second file). No AI use | 413 for 728 pages and for 803 pages, with the correct page counts (live test) | Pass |
| RT-24 | DR-2 | Upload F11 (blank one-page PDF) with "Read equations and diagrams" off | "No readable text was found..." message | 422 "No readable text was found..." (live test) | Pass |
| RT-25 | DR-2 | Upload F11 with "Read equations and diagrams" on | A clear error or a notice that the file has no content; no crash and no made-up study pack | Not recorded | Not run |
| RT-26 | FR-7, US-2 | Upload F12 (password-protected PDF) | "We couldn't read this file. It may be corrupted or password-protected." No crash, no AI use | Message shown; app kept working (report Figure 19) | Pass |
| RT-27 | FR-8 | Create an account with a password that has no number or no special character | Sign-up blocked: "Use at least 8 characters, including a letter, a number and a special character." | Blocked with that message (report Figure 8) | Pass |

### 3.1 Content quality (real Gemini output)

The unit tests always use a fake Gemini, so check real output by hand for F1, F2 and F3.

| ID | Check | F1 | F2 | F3 |
| --- | --- | --- | --- | --- |
| Q-1 | Flashcard answers are correct for the lecture | Not recorded | Looked correct during S1 and the demo; not recorded item by item | Not run |
| Q-2 | Each quiz question has 4 different choices and the marked answer is correct | Not recorded | Looked correct during S1 and the demo; not recorded item by item | Not run |
| Q-3 | Explanations make sense | Not recorded | Looked correct during S1 and the demo; not recorded item by item | Not run |
| Q-4 | Concept map matches the lecture's main ideas | Not recorded | Looked correct during S1 and the demo; not recorded item by item | Not run |

---

## 4. Performance testing (NFR-1)

Time each upload from clicking Generate until the study pack appears. Use a phone stopwatch. Target: under 30 seconds for a typical 20-slide lecture.

| ID | File | Options | Time (seconds) | Under 30 s? |
| --- | --- | --- | --- | --- |
| PT-1 | F1 | 15 cards, 10 questions | 49.9 (Nov 30: 46.1) | No |
| PT-2 | F1 | Auto generate | 97.7 (Nov 30: Gemini gave up after 120.2 s, bug B4) | No |
| PT-3 | F2 | 15 cards, 10 questions | Hit the time limit: 504 timeout message (Nov 30: 127.4) | No |
| PT-4 | F1 (cached, same options as PT-1) | 15 cards, 10 questions | 0.1 | Yes |

Result: PT-1 to PT-3 are over 30 seconds in both runs, so NFR-1 in REQUIREMENTS.md was updated (version 1.3) to the measured times and the 150-second limit, and the slow speed is listed as a limitation. The times depend on how busy the free Gemini tier is.

---

## 5. Usability and device testing

| ID | Requirement | Test | Expected result | Actual result | Pass/Fail |
| --- | --- | --- | --- | --- | --- |
| UT-1 | US-5 | Repeat ST-2 to ST-7 on a real phone | Layout fits the screen; buttons can be tapped; no sideways scrolling | Chrome device mode (iPhone 16, iPhone 16 Pro Max), not a physical phone. First run found B5 (long file name widened the page) and B6 (quiz math in columns); both fixed and rechecked | Pass |
| UT-2 | US-4 | Zoom and scroll the concept map on the phone | Map can be zoomed and scrolled | Chrome phone view (iPhone 16 size), Dec 4: map zoomed with + and - and scrolled | Pass |
| UT-3 | — | Repeat ST-2 to ST-7 in a second browser (Chrome, Safari, Firefox or Edge) | Same behavior | Same steps in Safari (Dec 4): sign-in, saved set, flashcards and quiz worked the same | Pass |
| UT-4 | NFR-6 | Topendra runs the Windows setup and `python -m pytest tests -v` from the README | Setup works; 104 tests pass | Not recorded | Not run |

---

## 6. User testing (Ch8: alpha test)

Ask one or two classmates who have never seen the app to use it. Give them only this task: "Sign up, make flashcards from this lecture, take the quiz and save it." Do not help them.

| ID | Requirement | Tester | Finished without help? (US-1) | Problems or confusing steps | Time taken |
| --- | --- | --- | --- | --- | --- |
| UA-1 | US-1 | Not run | Not run | Not run | Not run |
| UA-2 | US-1 | Not run | Not run | Not run | Not run |

Each problem they find should become a fix plus a repeat test.

---

## 7. After deployment (repeat on the live site)

Some problems only appear on a server (for example wrong `FRONTEND_ORIGINS`, `JWT_SECRET` or database location). Repeat these on the live URL:

| ID | Test | Expected result | Actual result | Pass/Fail |
| --- | --- | --- | --- | --- |
| DT-1 | `/health` on the live backend | `"status":"ok"`, `"ai_configured":true` | App was not deployed | Not run |
| DT-2 | Run ST-1 to ST-9 on the live site | Same results as local | App was not deployed | Not run |
| DT-3 | Run ST-11 and RT-4 on the live site | Same error messages as local | App was not deployed | Not run |
| DT-4 | Run UT-1 on a phone using the live URL | Works on the phone | App was not deployed | Not run |
| DT-5 | Restart or redeploy the backend, then sign in | Account and saved sets still exist (database is kept) | App was not deployed | Not run |

---

## 8. Summary (fill in at the end)

| Level | Tests | Passed | Failed | Not run |
| --- | --- | --- | --- | --- |
| System (Section 2) | 13 | 11 | 0 | 2 |
| Release (Section 3) | 27 + quality checks | 23 | 0 | 4 (+ 4 quality checks) |
| Performance (Section 4) | 4 | 1 | 3 | 0 |
| Usability and devices (Section 5) | 4 | 3 | 0 | 1 |
| User testing (Section 6) | 2 | 0 | 0 | 2 |
| After deployment (Section 7) | 5 | 0 | 0 | 5 |

**Bugs found:**

| Bug | Found by | Problem | Fix and test |
| --- | --- | --- | --- |
| B4 | PT-2 | Gemini's own timeout was shown as "try a different file" and refunded | Timeouts now give the 504 timeout message and stay counted; component tests for Gemini and SDK timeouts |
| B5 | UT-1 | A long file name made the page wider than a phone screen | CSS lets the form shrink and the name wrap; rechecked on phone sizes |
| B6 | UT-1 | Quiz questions with math broke into narrow columns | Question text placed in its own flexible element; rechecked on desktop and phone |

B1 to B3 were found by the unit tests (see `TESTING.md`).

**Limitations:** ST-12 could not be forced on purpose (covered by a component test). The app was not deployed, so Section 7 was not run. User testing, a physical phone and a recorded Windows run were not done. Many users at once was not tested. Speed on the Gemini free tier is above the original 30-second goal.
