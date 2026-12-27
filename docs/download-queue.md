# Replay download queue

## 1. Check progress from History

    [Filters]   1,395 games   [40 downloads queued]   0 replay downloads left today   [Refresh]

The button opens the full queue across filters and pages. It stays available at zero so you can pause future downloads or resume a paused queue.

## 2. Decide what should download next

    Replay downloads                              [Pause queue] [Close]
    40 queued including 1 individually paused.
    League replay limit reached  |  Retry Dec 27, 7 PM

    1   Ashe     ARAM Mayhem      [First] [Up] [Down] [Pause]  [Cancel]
        Dec 26, 8 PM
    2   Maokai   ARAM Mayhem      [First] [Up] [Down] [Resume] [Cancel]
        Dec 26, 7 PM  |  Paused

First moves a replay to the front. Arrows adjust priority one slot at a time. The worker skips individually paused and retry-delayed games. Reordering cannot override League's limit.

## 3. Pause during a download

    Replay downloads                             [Resume queue] [Close]
    New downloads paused. Current download will finish.
    Ashe    ARAM Mayhem                                 Downloading 42%

League owns the active transfer. Only pending rows have controls. Resuming the queue preserves individual pauses.

## 4. Recover a canceled replay

    Download canceled. Match stays in History.                   [Undo]

Undo restores the last canceled entry and its individual pause state. After restart, use Download & analyze on the match in History. Automatic sync respects cancellation.

## 5. Empty queue

    Replay downloads                              [Pause queue] [Close]
    No downloads waiting.

Close or press Escape to return to History. Completed analyses and saved replays are unaffected.
