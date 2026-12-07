# Champion attributes in the match overview

The overview keeps Scoreboard and Final stats as two compact, mutually exclusive views. The scoreboard remains the default; its chosen metric and player panel survive switching. This follows [Nielsen Norman Group's progressive disclosure guidance](https://www.nngroup.com/articles/progressive-disclosure/): secondary detail appears when requested rather than expanding every scoreboard row.

Final stats compares all ten champions in one table with stable Offense, Defense and Utility column groups. Right-aligned tabular numbers, consistent columns, compact player labels and team grouping support scanning and comparison, following [NN/g's comparison-table guidance](https://www.nngroup.com/articles/comparison-tables/). Eight essential attributes are visible immediately. More attributes only reveals additional fields with recorded evidence; it does not introduce empty speculative columns.

“Final” describes the end-screen view, not an invented exact-end snapshot. Each cell retains its own latest finite observation at or before match duration. Missing observations stay a dash, zero stays zero, and final summary totals are not substituted for champion attributes. Mixed-age rows show an observation-time range. Hover, keyboard focus and selection expose the actual timestamp in a visible source readout. Unverified percentage/rate encodings remain recorded values rather than receiving guessed conversions.

Date, mode/map and compact data quality belong to the stable match header. The overview no longer repeats date/mode, and the lower-page quality footer is removed. The header reserves metadata space while data loads and shows evidence counts rather than a fabricated completeness percentage.

Overview uses one endpoint slider because its scoreboard represents the match at one time. It has no start handle or draggable interval. Clicking an elimination selects its timestamp; Final returns to the end result. Summoner spell icons remain available from the saved match loadout while historical items and augment observations follow the selected time.
