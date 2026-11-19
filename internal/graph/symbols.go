package graph

import (
	"regexp"
	"strings"
)

// Symbol is a named thing defined in a file.
type Symbol struct {
	Name string `json:"name"`
	Kind string `json:"kind"` // func | method | type | class | heading
	Line int    `json:"line"`
}

const maxSymbols = 80

var (
	goFuncRe   = regexp.MustCompile(`^func\s+(\w+)\s*[\[(]`)
	goMethodRe = regexp.MustCompile(`^func\s+\([^)]*\)\s*(\w+)\s*[\[(]`)
	goTypeRe   = regexp.MustCompile(`^type\s+(\w+)\s`)
	pyClassRe  = regexp.MustCompile(`^class\s+(\w+)`)
	pyDefRe    = regexp.MustCompile(`^(\s*)(?:async\s+)?def\s+(\w+)`)
	jsFuncRe   = regexp.MustCompile(`^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*(\w+)`)
	jsClassRe  = regexp.MustCompile(`^\s*(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+(\w+)`)
	jsArrowRe  = regexp.MustCompile(`^\s*(?:export\s+)?const\s+(\w+)\s*(?::[^=]+)?=\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*(?::[^=]+)?=>`)
	tsTypeRe   = regexp.MustCompile(`^\s*(?:export\s+)?(?:interface|type)\s+(\w+)`)
	mdHeadRe   = regexp.MustCompile(`^#{1,6}\s+(.+?)\s*#*\s*$`)
)

// extractSymbols finds definitions with their 1-based line numbers (regex level, not a full parser).
func extractSymbols(ext, src string) []Symbol {
	var out []Symbol
	add := func(name, kind string, line int) {
		if len(out) < maxSymbols {
			out = append(out, Symbol{name, kind, line})
		}
	}
	for i, l := range strings.Split(src, "\n") {
		n := i + 1
		switch ext {
		case ".go":
			if m := goMethodRe.FindStringSubmatch(l); m != nil {
				add(m[1], "method", n)
			} else if m := goFuncRe.FindStringSubmatch(l); m != nil {
				add(m[1], "func", n)
			} else if m := goTypeRe.FindStringSubmatch(l); m != nil {
				add(m[1], "type", n)
			}
		case ".py":
			if m := pyClassRe.FindStringSubmatch(l); m != nil {
				add(m[1], "class", n)
			} else if m := pyDefRe.FindStringSubmatch(l); m != nil {
				if m[1] == "" {
					add(m[2], "func", n)
				} else {
					add(m[2], "method", n)
				}
			}
		case ".js", ".jsx", ".ts", ".tsx":
			if m := jsClassRe.FindStringSubmatch(l); m != nil {
				add(m[1], "class", n)
			} else if m := jsFuncRe.FindStringSubmatch(l); m != nil {
				add(m[1], "func", n)
			} else if m := jsArrowRe.FindStringSubmatch(l); m != nil {
				add(m[1], "func", n)
			} else if m := tsTypeRe.FindStringSubmatch(l); m != nil {
				add(m[1], "type", n)
			}
		case ".md":
			if m := mdHeadRe.FindStringSubmatch(l); m != nil {
				add(m[1], "heading", n)
			}
		}
	}
	return out
}
