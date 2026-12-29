---
name: worksheet-answers
description: Answer a PDF worksheet, homework sheet, exam prep, practice test or study guide by writing the answers onto the original PDF in handwriting. Use this whenever the user gives a PDF with questions, blanks, tables, multiple choice or form fields and wants it answered, filled in, completed or solved, even if they only say "do this" or "answer these", and even if they do not mention handwriting. It finds every blank and writes, checks and saves the answers, so do not work out positions or write PDF code yourself. Not for making new worksheets, or for contracts and official forms.
---

# Worksheet answers

`scripts/worksheet.py` finds the blanks and does the writing: Patrick Hand font, black ink, printed text untouched, same file name. Your job is to get the answers right and make them sound like the user.

## Steps

1. Find the blanks:

   ```bash
   python3 <skill folder>/scripts/worksheet.py find "worksheet.pdf"
   ```

   This prints the questions with an ID at each place an answer can go, and how much fits there. It also saves pictures of the pages with the IDs drawn on. Look at a picture when a question depends on a figure or graph, when the printed text looks jumbled, or when an ID is unclear.

2. Work out the answers. Use any notes or textbook pages the user gave before your own knowledge. Check calculations by running them.

3. Write `answers.json`:

   ```json
   {
     "b1": "mitochondrion",
     "b2": "Plant cells have a cell wall because it keeps their shape.",
     "b3": "1. First I take 6 away from both sides, so 2x = 8.\n2. Then I divide both sides by 2, so x = 4.",
     "c2": true
   }
   ```

   `b` IDs take text. `c` IDs take `true`, which circles an option or ticks a box. IDs that are not real blanks, such as the empty space under a title, can be left out. `\n` starts a new line. Powers and formulas work as `x²`, `H₂O` or `e^{2x}`.

4. Write them onto the PDF:

   ```bash
   python3 <skill folder>/scripts/worksheet.py fill "worksheet.pdf" answers.json
   ```

   If an answer is too long, covers printed text or breaks a style rule, nothing is saved and the message says what to fix. The finished PDF goes into an `answered` folder under its original name. Use `--out FOLDER` to choose another folder.

5. Look at the finished pictures once, then give the user the PDF. Mention any question you left empty or were unsure about. Do not repeat all the answers in the chat.

## How the answers should sound

The user hands this in as their own work, so it should read like a student wrote it by hand.

- Use short, simple, everyday full sentences. A gap inside a printed sentence, a table cell or a short line takes just the missing words.
- Do not use parentheses, arrows, bullet points or note-style fragments. Number steps as "1."
- Answer in the language of the worksheet, at the level of its class.
- Do not fill a big space just because it is there. Two or three sentences usually do.
- Leave the name, date and class empty unless the user gave them.

Some maths cannot be written without parentheses, such as f(x) or the point (2, 3). Only then add `"allow_parentheses": ["b4"]` with the IDs concerned.

## When a blank has no ID

This happens with scanned pages, labels on a diagram, or a gap beside a figure. Add the place yourself, in points from the top left corner of the page. Pictures are 90 dots per inch, so points = pixels × 0.8. Pictures of scanned pages have a grid already marked in points.

```json
{
  "manual": [
    {"page": 1, "rect": [245, 112, 400, 127], "text": "mitochondrion"},
    {"page": 1, "rect": [188, 285, 200, 297], "mark": "circle"}
  ]
}
```

`rect` is left, top, right, bottom. `mark` can be `circle` or `tick`. Compare the finished picture closely, because on a scan the script cannot see the printed text.

If there is truly no room for an answer, leave it out and tell the user which one.

The script needs the Python packages pdfplumber, pypdf, reportlab and Pillow.
