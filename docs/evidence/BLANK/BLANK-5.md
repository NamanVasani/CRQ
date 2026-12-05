# BLANK-5: five customer screens emptied for a redesign

## What this task is
Naman wants to redesign the customer screens one at a time. To start from a clean page, five of the six
screens are now empty: each shows only its title. The Dashboard is unchanged.

## What was emptied
| Screen | What is left |
|---|---|
| My Business | the title "My Business" |
| Action Plan | the title "Action Plan" |
| Security Habits | the title "Security Habits" |
| Alerts & Reports | the title "Alerts & Reports" |
| Settings | the title "Settings" |

Everything else inside these five screens (help boxes, cards, forms, tables, buttons, dialogs) was taken out of
`app/web/index.html`. The JavaScript that filled them is still there, but it now checks that its screen exists
and stops quietly if it does not. That way there are no errors in the browser console. Files changed: `customer.js`, `upload.js`,
`actionplan.js`, `reports.js`, `alerts.js`, `settings.js`, `orgs.js`, `dashboard.js`, `modules.js`.

## What was kept
- The Dashboard and everything on it. Its links into the empty screens ("+ Add software", "Do this first",
  Getting started steps) still work: they open the empty screen.
- The left menu with all 6 items. The red alerts badge still updates: `reports.js` still asks `/api/v2/alerts` for the count.
- The header (business name, data status, email, Log out), the login and sign-up pages.
- All backend Python code, APIs and data files: none changed.
- Expert view: its on/off switch lived in Settings, so the expert screens can no longer be reached from the menu.
  Their HTML and code are kept and hidden (Advanced view is off by default). If the Advanced view was already switched on in a browser, it stays on there.

## Checks
- New test `tests/test_blank5_browser.py`: opens all 6 screens at desktop (1280) and phone (390) width. On each emptied
  screen it checks that the title is the only thing in the module. It also checks that there are zero console errors (including
  CSP violations) and that "+ Add software" from the Dashboard opens My Business. A third test checks that the expert
  screens stay hidden.
- Full suite before: 888 tests. After: 854 tests (37 removed UI test cases, 3 new), 0 failed, 0 skipped.
- ruff clean. No `*.db` file created in the repo.

## Browser tests removed with the UI (rebuild with the new designs)
These tests drove the old screens and could not work without them. No backend, API or unit test was removed.
`test_owner_flow` had 4 parameter cases. `tests/test_csv1_browser.py` and `tests/test_r1a_ui.py` became
empty and were deleted. `tests/test_r1b_browser.py` keeps its fixtures, because other tests use them.

- `tests/test_browser.py::test_browser_backup_made_and_drilled_from_the_screen`
- `tests/test_browser.py::test_browser_getting_started_checklist_ticks_itself`
- `tests/test_browser.py::test_browser_isolation_owner_sees_people_and_makes_an_invite`
- `tests/test_browser.py::test_browser_modules_each_has_help_and_content`
- `tests/test_browser.py::test_browser_totp_set_up_log_out_and_log_in_with_a_code`
- `tests/test_browser.py::test_browser_v2_action_plan_budget_details_and_mark_done`
- `tests/test_browser.py::test_browser_v2_advanced_view_is_off_by_default_and_reveals_the_expert_cards`
- `tests/test_browser.py::test_browser_v2_alerts_in_plain_words_with_details`
- `tests/test_browser.py::test_browser_v2_my_business_upload_a_list`
- `tests/test_browser.py::test_browser_v2_my_business_wizard_adds_things_with_their_cost`
- `tests/test_browser.py::test_browser_v2_reports_progress_compliance_and_one_page_summary`
- `tests/test_browser.py::test_browser_v2_security_habits_score_and_rupees`
- `tests/test_browser.py::test_browser_v2_settings_change_password_button`
- `tests/test_csv1_browser.py::test_every_step_is_shown_and_photographed`
- `tests/test_csv1_browser.py::test_owner_file_imports_completely_in_the_browser`
- `tests/test_csv1_browser.py::test_problems_fix_inline_cancel_and_errors_with_retry`
- `tests/test_csv1_browser.py::test_upload_card_is_clean`
- `tests/test_fix_m1.py::test_fix_m1_dropdown_flow_other_edit_delete_and_empty_state`
- `tests/test_fix_m1.py::test_fix_m1_phone_width_nothing_cut_off`
- `tests/test_fix_m2_browser.py::test_owner_flow`
- `tests/test_fix_m3.py::test_browser_shell_alerts_reports_and_settings`
- `tests/test_r1a_ui.py::test_r1a_my_business_badges`
- `tests/test_r1b_browser.py::test_r1b_signup_asks_about_the_business_and_starts_empty`
- `tests/test_r1b_browser.py::test_r1b_wizard_presets_sizes_and_skips_versions_for_custom_software`
- `tests/test_r1c.py::test_habits_and_plan_agree_in_the_browser`
- `tests/test_r1c.py::test_phone_business_cards_and_short_header`
- `tests/test_r1c.py::test_slow_save_shows_saving`
- `tests/test_r1c.py::test_viewer_sees_no_edit_buttons_and_invite_link`
- `tests/test_ui_w1.py::test_ui_w1_my_business_tabs_add_edit_delete`
- `tests/test_ui_w1.py::test_ui_w1_six_modules_in_order_with_the_wireframe_look`
- `tests/test_ui_w2.py::test_ui_w2_action_plan`
- `tests/test_ui_w2.py::test_ui_w2_alerts_and_reports`
- `tests/test_ui_w2.py::test_ui_w2_security_habits`
- `tests/test_ui_w2.py::test_ui_w2_settings`

## Screenshots (desktop 1280)
![Dashboard](BLANK-5-home.png)
![My Business](BLANK-5-business.png)
![Action Plan](BLANK-5-actions.png)
![Security Habits](BLANK-5-habits.png)
![Alerts & Reports](BLANK-5-alerts.png)
![Settings](BLANK-5-settings.png)
