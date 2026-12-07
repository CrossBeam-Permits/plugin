# Layout options: let the owner pick before you draw the set

Read this when the scope says what to build but not how to lay it out: a garage conversion, an addition, a new unit, a new kitchen or bath layout, a small commercial space. It runs after the stage 4 read-back of the existing conditions and before the stage 6 set. Builders ask for it in their own words: "give me two options based on the scope", "show A1 and A2", "what layouts fit". Skip it when the owner already gave you the layout (a sketch of the proposed plan, a designer's plan, "same as the drawing I sent").

The point is one page the owner can decide from: two to four layouts drawn to scale on the same measured shell, side by side, each with its areas, its code checks and its trade-offs. The page is not a permit drawing and never goes into the set.

## 1. Before you draw options

1. The existing conditions are confirmed (stage 4) and in `project.json`. Every option draws on the same shell.
2. Run stage 5 for the elements every option shares (room sizes and ceiling heights for the room uses the owner named, egress, bath and kitchen clearances, setbacks when an option grows the footprint), in one `crossbeam_rules` call, and copy the `kit_checks` into `rules`. The options page checks each option against these rules. A rule only one option needs can wait until that option is picked.
3. If a feasibility site file came first (`site-file.md`), import it before this step: its limits are already rules.

## 2. Make the options different on purpose

Two to four options, each a real alternative, not the same plan nudged. Vary what changes the owner's life or cost: bedroom or studio, where the bath sits (plumbing run, privacy), an addition or none, the kitchen on which wall, one entry or two. Name each option by what it is (ONE BEDROOM, OPEN STUDIO, BEDROOM + 200 SF STORAGE) and number them A1, A2, A3 (or the builder's own names).

Every option must meet the rules you know, or say plainly which rule it breaks and what relief it would need (`01-scope.md` section 6). Never hide a failure to make an option look better.

## 3. Write them in project.json and the options folder

Each option is an entry in `options` and a script in the project's `options/` folder:

```json
"options": [
  {"id": "A1", "title": "ONE BEDROOM", "script": "options/a1.py",
   "summary": "Bedroom and bath across the back; living room and kitchenette at the front.",
   "values": {"bed_s": {"v": 135.5, "status": "PROPOSED"}},
   "show": [{"label": "BEDROOM", "text": "{bed_area:sf}"}, {"label": "LIVING / KITCHEN", "text": "{liv_area:sf}"}],
   "pros": ["Separate bedroom with its own egress window"], "cons": ["Smaller living room"]}
]
```

- `values` holds what differs for this option only: partition positions, room sizes, door and window positions, an addition's size. New design values are PROPOSED; areas are DERIVED with `unit: "sf"`. An option may also replace `walls`, `openings`, `rooms`, `fixtures`, `stairs` or `guards` as whole lists.
- `show` lists the facts the owner compares, printed under the plan: room areas, total area, an addition's size.
- `pros` and `cons` are short and honest, in the owner's terms (light, privacy, cost, plumbing run, what it gives up).

The script draws the option's plan the way a sheet script draws a plan (`kit-plans.md`), with two functions:

```python
import common                      # the project's shared shell, as the sheet scripts use it

def extents(kit):                  # real inches the plan needs, dimensions included
    return common.plan_extents(kit.project)

def draw(kit, v):                  # draw into view v; kit.project carries this option's values
    p = kit.project
    s = common.shell(v, p)
    ...
```

Write the plan once, where both the options page and the set can use it: put it in a module in `sheets/` (for example `sheets/plan_one_bed.py` with `draw(kit, v)`), and let `options/a1.py` import it. The proposed plan sheet then calls the same `draw`, so the plan the owner picked is the plan that is drawn. `examples/garage-adu` shows this with A1 (one bedroom) and A2 (open studio).

## 4. Build the page and show it

```
python3 -m permitkit options project.json      # build/options/options.pdf, options.png, options.json
```

All options share one scale, so the owner compares like with like. Under each plan the page prints the summary, the `show` facts, the code checks (how many rules pass, warn and fail, and each one to resolve) and the pros and cons. The status label reads LAYOUT OPTIONS FOR OWNER SELECTION - NOT FOR PERMIT OR CONSTRUCTION.

Send the PNG (or the PDF) with one short message: the options in a line each, which one you would pick and why when one is clearly better, and one question: "Which one, or a mix?" Follow `asking-the-owner.md`.

## 5. When the owner picks

1. Record the choice in `logs/decisions.md` as a DEC entry, with the owner's words and what they changed ("A1, but put the closet on the other wall").
2. Apply any change the owner asked for to that option and rebuild the page if the change is more than a nudge.
3. Write it into the project:

   ```
   python3 -m permitkit options project.json --pick A1
   ```

   The option's values and lists become the project's; every option stays in `options` with `chosen` true or false, as the record of what the owner saw. The chosen option also keeps `replaced`, what the pick overwrote, so the options page and a later pick start from the layout before the pick. `--pick` refuses an option that would leave `project.json` invalid.
4. Point the proposed plan sheet at the chosen option's `draw` (or copy it into the sheet script), update `logs/scope.md` and the scope lines, and go on to stage 5 for what the chosen layout adds, then stage 6.

A mix ("A2's bath with A1's bedroom") is a new option: write it as A3, show it, and pick it.

## 6. Feasibility, 3D and photos

- An option that grows the footprint changes setbacks and coverage: check it against the site rules before you show it, and say on the page which limit it comes closest to.
- A 3D view of the chosen option helps the owner see it (`3d-views.md`): offer it after the pick, not for every option.
- The options page is for the owner. Send it to anyone else (the client of a builder, a lender) only with the owner's yes for that recipient (non-negotiable 2).
