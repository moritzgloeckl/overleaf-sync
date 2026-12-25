# The README's demo GIF. Record it from the repository root, with overleaf-sync installed:
#   vhs docs/demo/demo.tape
# It runs the real `ols` against a folder standing in for Overleaf (see demo_overleaf.py and setup.sh).

Output docs/demo/demo.gif

Require python3

Set Shell bash
Set FontSize 17
Set Width 1100
Set Height 880
Set Padding 28
Set WindowBar Colorful
Set BorderRadius 10
Set Margin 20
Set MarginFill "#4f8a3c"
Set Theme "Catppuccin Mocha"
Set TypingSpeed 45ms

Hide
Type "source docs/demo/setup.sh $(mktemp -d) && clear" Enter
Sleep 6s
Show

Type "# Edited here: results.tex. On Overleaf: intro.tex. On both: main.tex" Enter
Sleep 700ms
Type "ols" Enter
Sleep 4.5s
Type "l"
Sleep 600ms
Enter
Sleep 6s
