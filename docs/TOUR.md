# A tour of Kairo

[Run the sample inbox](../README.md#run-the-demo) · [Setup](DEVELOPMENT.md) · [Gmail configuration](GMAIL.md)

These screenshots show a local account named `demo`. All employers, messages, dates and compensation examples come from the [synthetic fixtures](../backend/kairo/applications/examples.py). Dates are relative to the first demo run.

## 1. Start with Overview

Choose **Demo workspace** in the top bar. Five open applications appear in the chart. Two have reached Interview and one has an offer. The two items under **Needs attention** are a task with an uncertain time zone and a rejection without enough information to identify a role.

![Overview showing stage counts, appointments and two items needing attention](images/overview.png)

## 2. Compare two roles at one employer

Choose **Applications** and search for `Northstar Labs`. The designer role is still acknowledged. The engineering role advanced when a new thread referenced the original application ID. An interested recruiter at Cedar Systems appears separately from the application count.

![Application list with distinct roles at Northstar Labs](images/applications.png)

Use the board icon beside the list control to group the same records by stage. Select a card in either view to open its details.

![Board view grouping the demo applications by stage](images/board.png)

## 3. Inspect a decision

Open **Northstar Labs → Platform Engineer** and expand the two timeline entries. Both reference `NS-4812`. The Product Designer receipt has a different identifier.

![Platform Engineer details showing the acknowledgment and later interview](images/timeline.png)

Open **Willow Works** to inspect the amended offer and revised interview date. The original and replacement belong to the same appointment. A deadline or a task can change without changing the application stage.

## 4. Resolve ambiguity

Open **Review** from the sidebar. Expand **Unclear candidacy** to see why Kairo held the rejection. Pick a destination to preview its effect. Cancel to leave the demo unchanged. If you confirm, open the destination timeline to undo the correction.

![Review page with ambiguous evidence and a scheduling issue](images/review.png)

For Gmail, search by sender, company or role. **Recheck and track if confirmed** can resolve an untouched review entry when the source supports a recognized invitation or screening receipt. **Find earlier Gmail from this sender** lists up to ten earlier messages from the past 90 days, including dates outside the initial import. It leaves the import window unchanged.

## 5. Choose your workspace and settings

Switch to **My applications** for your own records. You can use **Add application** without a mailbox. In **Settings**, choose a display time zone and save it. This controls display only. Missing source time zones still require clarification.

For the optional [Gmail integration](GMAIL.md), configure the backend first. **Start with** selects the initial import window. A reconnect keeps existing coverage.

![Settings showing the Gmail import window, connection button and display time zone](images/settings.png)

## 6. Check the mobile layout

At phone width, navigation moves to the bottom of the screen. The stage chart and summary cards use the same tracker data.

<img src="images/overview-mobile.png" width="320" alt="Kairo Overview in a 390-pixel browser viewport with bottom navigation">
