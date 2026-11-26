# VHS documentation: https://github.com/charmbracelet/vhs
Output docs/demo.gif

Set Shell "zsh"
Set FontFamily "SF Mono"
Set FontSize 16
Set Width 1000
Set Height 520
Set Padding 24
Set Theme "TokyoNight"
Set TypingSpeed 35ms
Set PlaybackSpeed 1.0

Type 'uvx api-everything probe "https://hn.algolia.com/?q=playwright"'
Enter
Sleep 2.5s

Type "uvx api-everything serve &"
Enter
Sleep 1.8s

Type "curl -s 'http://127.0.0.1:8750/v1/run/hackernews.search?q=playwright' | jq ."
Enter
Sleep 4.5s
