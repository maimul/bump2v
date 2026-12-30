# The demo GIF in the README. Re-record it from the repo root, with the bump2v you want to show
# on PATH (VHS: https://github.com/charmbracelet/vhs):
#   vhs docs/demo/demo.tape
# setup.sh makes a throwaway project in a temporary folder, so nothing else is touched.
Output docs/demo/demo.gif

Require bump2v
Require git

Set Shell "bash"
Set FontSize 16
Set Width 960
Set Height 600
Set Padding 18
Set TypingSpeed 45ms
Set Theme "GitHub Dark"

Hide
Type "export BASH_SILENCE_DEPRECATION_WARNING=1; source docs/demo/setup.sh"
Enter
Sleep 2s
# The first frame is what shows where animation is off, so it says what follows.
Type "# A Node project at 1.4.2: bump2v init, then plan auto, then auto"
Show
Sleep 1.5s
Enter
Sleep 300ms

Type "bump2v init"
Sleep 400ms
Enter
Sleep 2.5s

Type 'git add .bumpversion.cfg && git commit -qm "chore: version with bump2v"'
Sleep 300ms
Enter
Sleep 1s

Type "bump2v plan auto"
Sleep 400ms
Enter
Sleep 5s

Type "bump2v auto"
Sleep 400ms
Enter
Sleep 6s
