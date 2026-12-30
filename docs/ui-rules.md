# UI rules

Rules for the screens of a business application that people work in all day, such as an ERP: entry forms, lists, reports, prints, and the pages around them, in English and in Arabic.
Each rule has a number and an example. The [qa-checklist skill](checklist.md) compares the pictures of a changed screen with them and names what is left open by number.
The rules say what a screen does; the guides of the [modern-web-guidance](https://github.com/GoogleChrome/modern-web-guidance) skill say how to build it, and where the two disagree, the rule wins.
*Checked* marks a rule that is covered in part by a test in a package behind such screens, or by [`qa-gates shots`](shots.md). A person or an agent still looks at the picture.

## A form

1. **An entry page adapts to the width it is given.** Fields shrink to what they hold, and the less used ones move to a second row, before anything scrolls sideways. Example: an invoice line shows item, store, quantity, price and total at a window width of 1280, 1366, 1440 and 1920 px, and in the narrower windows its discount and note stand in a second row. *Checked*
2. **A field is as wide as what it holds.** A number field holds a million with three decimals and stops there; names and pickers get the rest. Example: a quantity box is as wide as `1000000.000`. *Checked*
3. **A picker shows the chosen name.** Its edit and add icons take less room than the name. Example: the agent box reads "Northern region agent", and not "Nor...". *Checked*
4. **Notes opens two lines high** and grows while a person types. Example: six lines of text are all in view without a scroll bar in the box. *Checked*
5. **A document is one page.** Its fields and its lines stand below each other, and tabs need a good reason. Example: the lines of an invoice are in view under the customer.
6. **Ask for what the case needs.** A field that does not apply to the earlier answers is disabled or hidden. Example: a cash sale does not ask for a due date.
7. **A choice offers "Other" with a text box** when a person may have an answer the list does not hold. Example: "Why was it returned?" offers Damaged, Wrong item, and Other.
8. **Entry works from the keyboard.** Enter and the arrows move between the cells of an entry sheet, saving has a shortcut, and the page names its keys. Example: `Alt+E` saves. *Checked*
9. **Typed work survives a bad connection.** The page says that a value is not saved yet, tries again by itself, and Save waits for it. Example: "Not saved yet: waiting for the connection." beside the line. *Checked*
10. **Ask before a risky save, and let the person decide.** Where a business wants a hard stop, a setting gives it one. Example: a sale takes an item below zero: "Save anyway" or "Go back". *Checked*
11. **A value reads as it was entered**, in full. A quantity can be a fraction; zeros at the end are each project's choice. Example: 2.375 kg reads 2.375, and two lines of the same item stay two lines, on the screen and on paper.

## A list or a table

12. **A wide table scrolls inside its own box**, and the page around it stands still. Example: a report with twelve month columns moves sideways while its title and filters stay in place. *Checked*
13. **A heading stands over its column**, on the same side as the values. Example: in Arabic both stand at the right.
14. **Show names; leave codes out of the way.** A code gets a column when its reader works with it. Example: the list shows the supplier's name, and the code is on the supplier's page.
15. **A list of daily documents can show the day beside the date.** It is a setting, off by default. Example: "Saturday 2026-12-19".

## A report

16. **The title is short and says what the number is.** Leave out what the filters already say. Example: "Average quantity out per day", and not "Quantity out" or "Quantity out up to date".
17. **The description carries the rule behind the number**, under the title and in the menu, with a worked number where it helps. Example: "Quantity sold in the last 30 days, divided by 30: 60 pieces read 2 a day." *Checked*
18. **Filters are compact and always in view**, and the table or the chart is on the first screen with them. The date range takes one line. Example: one band of filters above the table.
19. **Filters are what the reader thinks in**: a customer, an item, a period. Each appears once, and links to internal records stay out. Example: a sales report offers no filter for the number of a stock movement.
20. **A filter is easy to fill.** A record is found by typing part of its name, and dates come from a calendar with ready periods. Example: "Last month" fills both dates. *Checked*
21. **A report says which period it covers.** Example: "From 2026-01-01 to 2026-12-31", or "As of 2026-12-31" for a balance. The end date is included. *Checked*
22. **Rows without a group value stay in the report** and are named. Example: sales without an agent stand in a last row, "Empty values". *Checked*

## A print

23. **A document prints from the page it is on**, with a print button in view. Example: a saved invoice has Print beside Save.
24. **The paper holds the document alone**: no menu and no top bar. Portrait or landscape is chosen in the browser's print dialog. Example: a printed invoice starts with the company's name.
25. **Paper is for reading.** Take the empty space out first, then make the type larger. Example: tighter margins let the same 40 lines print in 11pt type.

## Every page

26. **Every page has its own title**, in the heading and in the browser tab, clear of the breadcrumbs and close to its content. Example: "Sale 1008 | Company name". *Checked*
27. **Arabic is a mirror of English.** Buttons, headings, breadcrumbs and floating boxes change sides, and the minus stays in front of its number. In Arabic, numbers stand at the right edge of their field. Example: "Add another line" is at the left in English and at the right in Arabic. *Checked*
28. **What works on a desktop works on a phone.** Language, theme and menu are there too, and a hint that shows on hover can also be reached by a tap or read on the page. Example: a report's description opens on hover in the menu and stands under the title of the report. *Checked*
29. **Space belongs to the work.** The top bar scrolls away and by default comes back on scrolling up; headings, filters and empty areas stay small. Example: closing the side menu makes the form wider. *Checked*
30. **A reader can change the language on every page**, the login page included. A site with one language shows no language menu. Example: the login page of a site in Arabic and English has the menu. *Checked*
31. **Words are those of the shop and the office**, and a translation says what a native speaker would say. In doubt about a word, ask a person who works with it. Example: a report over all customers is "Customer balances", and not "Customer balance".
32. **Text is readable in light and in dark mode**, with enough contrast. Example: the text of a code box changes colour together with its background. *Checked*
33. **Long lists have a search.** Example: a field above 89 reports filters them while typing.
34. **An empty group shows no heading.** Example: without favourites there is no "Favourites" in the menu.
35. **An error page has two ways out**: back, and to the start page. It shows no menu. Example: "Page not found" with the buttons Back and Home.
36. **The user guide opens from the top bar**, and has its own page with its own menu. Example: Help in the top bar opens the guide, and the guide's side menu lists its chapters.
37. **A test site says that it is one**, on every page and on every print. Example: an orange band at the top.
38. **A project can change or turn off a part of a screen with a setting.** The default suits a common business. Example: one setting takes the balances box off the invoice.
39. **A refusal says why, and what to do next.** Example: "This card is used on two dashboards. Remove it there first."
