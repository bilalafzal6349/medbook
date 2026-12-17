# Use case and business flow diagrams (sources)

Plain Python that writes SVG, rendered to PNG (2x) with the pre-installed Playwright Chromium.

```bash
cd docs/diagrams/use_cases_v2/src
python3 run.py business_flow.py use_case.py seq_booking.py act_emergency.py act_nearby.py act_cancel.py vault_flow.py vault_simple.py vault_simple_en.py glance.py booking_simple.py visit_loop.py vitals_future.py
```

PNGs and SVGs are written to `docs/diagrams/use_cases_v2/`. Use case descriptions live in the report doc.

The report uses `01_business_process_flow_rotated.png` (the swimlane turned 90 degrees so it fills a portrait page):
`python3 -c "from PIL import Image; Image.open('../01_business_process_flow.png').rotate(90, expand=True).save('../01_business_process_flow_rotated.png')"`
