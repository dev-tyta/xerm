package graph

import "strings"

// stripNoise blanks comments and string literals so that a name mentioned in prose or a message is not
// mistaken for a use of that symbol. Newlines are kept. Handles //, /* */, #, "..", '..', `..` and
// Python triple quotes; it is a lexer-level approximation, not a parser.
func stripNoise(ext, src string) string {
	hashComments := ext == ".py" || ext == ".sh" || ext == ".yml" || ext == ".yaml" || ext == ".toml"
	slashComments := !hashComments
	var b strings.Builder
	b.Grow(len(src))
	n := len(src)
	for i := 0; i < n; {
		c := src[i]
		switch {
		case slashComments && c == '/' && i+1 < n && src[i+1] == '/':
			for i < n && src[i] != '\n' {
				i++
			}
		case slashComments && c == '/' && i+1 < n && src[i+1] == '*':
			i += 2
			for i+1 < n && !(src[i] == '*' && src[i+1] == '/') {
				if src[i] == '\n' {
					b.WriteByte('\n')
				}
				i++
			}
			i += 2
		case hashComments && c == '#':
			for i < n && src[i] != '\n' {
				i++
			}
		case ext == ".py" && (strings.HasPrefix(src[i:], `"""`) || strings.HasPrefix(src[i:], "'''")):
			q := src[i : i+3]
			i += 3
			for i < n && !strings.HasPrefix(src[i:], q) {
				if src[i] == '\n' {
					b.WriteByte('\n')
				}
				i++
			}
			i += 3
		case c == '"' || c == '\'' || (c == '`' && ext != ".py"):
			q := c
			i++
			for i < n && src[i] != q && (q == '`' || src[i] != '\n') {
				if src[i] == '\\' && q != '`' {
					i++
				}
				if i < n && src[i] == '\n' {
					b.WriteByte('\n')
				}
				i++
			}
			i++
			b.WriteByte(' ')
		default:
			b.WriteByte(c)
			i++
		}
	}
	return b.String()
}
