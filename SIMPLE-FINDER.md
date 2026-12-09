# Separate simple iPhone finder

Open http://127.0.0.1:8765/simple or double-click **Start Simple iPhone Finder.cmd**. Refresh an already-open page after an update. The original dashboard remains at `/`, with its original HTML, CSS and JavaScript unchanged.

## One visit per room

1. Click **Search with this laptop**. No phone, QR code or Apple sign-in is needed.
2. Carry the laptop into Room 1, press **Check Room 1**, and hold still for 20 seconds. Keep the laptop facing roughly the same way during each check.
3. Repeat in Rooms 2 and 3. Each check gathers every matching Apple-associated or iPhone-named signal heard during that window, including faint signals and signals first heard after the check starts. There is no signal-selection step.
4. Read the comparison table. Each row follows one signal address; its latest dBm value appears directly under the corresponding room heading. Values closer to zero are stronger. For the same signal, -45 dBm is stronger than -68 dBm. Compare rooms within a row; readings do not give metres or prove a phone's location.
5. If helpful, repeat all three room checks. The app retains up to three checks per room and compares the latest two complete sets. It distinguishes a first comparison, a repeated strongest room, changed winners, similar readings and insufficient data. A 4 dB difference from the next-strongest room is only a heuristic for a clear difference, not a positioning guarantee.

All three rooms need usable readings for a signal before the app names a strongest room. Each measurement uses only samples received during its own 20-second window, requires at least three observed sample-seconds, and needs a sample within the final six seconds. A high packet count within one second does not count as several observed seconds. Earlier room readings never substitute for a failed latest check. Empty or intermittent checks produce explicit missing-data states.

The results initially show four signals with the most usable latest room readings. **Show all** reveals every retained measured or attempted signal. The optional nearby preview also starts with four cards; this display limit does not restrict room sampling. Numerical readings are under room headings; addresses and sample counts stay in **Signal details**. **How to read signal numbers** contains a labelled example.

## What is retained

Room checks remain in server memory when you refresh the page or stop scanning. A new search or server restart clears them. Stopping during a check cancels that check and saves no partial visit; earlier completed visits remain. Optional room names are page-local aliases for the three fixed room labels. Signal labels are stable during a search and across page refreshes. They are labels, not proximity ranks.

Different Bluetooth addresses remain separate, even if one phone may be changing addresses. The app cannot prove they belong to the same device. Missing measurements do not prove the phone is absent from a room. Raw manufacturer payloads are not stored, and Bluetooth observations are not written to disk by the app.

## Limits

Apple company ID and an iPhone-like broadcast name are hints, not proof of model, ownership or indoor location. Watches, earbuds, neighbors' devices and other advertisers may appear. A house's area and thin walls do not define a reliable radio boundary. There is no guaranteed distance, direction, room accuracy or lost-phone identification.

PC discovery can miss isolated or sleeping devices. PC discovery cannot reliably distinguish Wi-Fi from Ethernet connections. These caveats are repeated in the UI's device-related views.

Apple Play Sound remains an optional disclosure. It explains email/password sign-in instead of a QR-code/passkey flow, plus Apple's documented Find Devices option if a verification code from the missing device is unavailable. This local app never receives Apple credentials and cannot ring the phone itself.

## Implementation and checks

Separate assets: `static/simple.html`, `simple.css`, `simple_model.js`, `simple.js`. The added protected endpoint `/api/finder/rooms/start` starts the multi-signal survey. The original single-target `/api/finder/room/start` endpoint and original dashboard behavior are retained. Both measurement modes share one scanner and cannot overlap room checks.

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -q
node tests/simple_model.test.js
node tests/survey_model.test.js
node tests/startup_transport.test.js
node --check static/simple.js
```

Validation on December 8, 2026: 53 Python tests, 13 original model checks, 15 survey-model checks, 10 static-demo checks and startup transport checks passed. Actual-radio browser tests completed six 20-second room checks at one stationary laptop position, covering all three buttons twice, multiple simultaneous signals, retained results after refresh/stop, and cancelling a later check. Separate synthetic rendering examples checked repeated/changed/similar/missing outcomes and custom room labels. Desktop 1200×900 and mobile-emulated 390×844 layouts were checked. These tests do not establish physical three-room location accuracy or a confirmed phone identity.

Sources: [Bluetooth SIG assigned numbers](https://www.bluetooth.com/wp-content/uploads/Files/Specification/HTML/Assigned_Numbers/out/en/index-en.html), [Bleak advertisement data](https://bleak.readthedocs.io/en/stable/backends/index.html), [Apple Play Sound](https://support.apple.com/guide/icloud/mmfc0f19b5/icloud).
