# VHS documentation: https://github.com/charmbracelet/vhs
Output docs/demo.gif

Set Shell "zsh"
Set FontFamily "SF Mono"
Set FontSize 16
Set Width 1000
Set Height 520
Set Padding 24
Set Theme "TokyoNight"
Set TypingSpeed 40ms
Set PlaybackSpeed 1.0

Type "api-everything record https://news.ycombinator.com"
Enter
Sleep 1.5s

Type "api-everything serve &"
Enter
Sleep 1.2s

Type "curl -s 'http://127.0.0.1:8750/v1/run/hn.search?q=fastapi' | jq ."
Enter
Sleep 3.5s
