package graph

import (
	"hash/fnv"
	"math"
	"sort"
)

// Pos is a node position in the unit square.
type Pos struct{ X, Y float64 }

// Layout computes a deterministic force-directed layout: connected files attract, all files repel (only
// nearby ones, via a grid, so 2,000 nodes stay fast), communities start in their own region of the canvas.
func Layout(g Graph) map[string]Pos {
	n := len(g.Nodes)
	out := make(map[string]Pos, n)
	if n == 0 {
		return out
	}
	if n == 1 {
		out[g.Nodes[0].ID] = Pos{0.5, 0.5}
		return out
	}
	idx := map[string]int{}
	for i, nd := range g.Nodes {
		idx[nd.ID] = i
	}
	connected := make([]bool, n)
	for _, e := range g.Edges {
		a, ok1 := idx[e.From]
		b, ok2 := idx[e.To]
		if ok1 && ok2 && a != b {
			connected[a], connected[b] = true, true
		}
	}
	x, y := make([]float64, n), make([]float64, n)
	comms := 1
	for _, nd := range g.Nodes {
		if nd.Community+1 > comms {
			comms = nd.Community + 1
		}
	}
	for i, nd := range g.Nodes {
		h := fnv.New64a()
		h.Write([]byte(nd.ID))
		s := h.Sum64()
		jx, jy := float64(s&0xffff)/65535.0, float64((s>>16)&0xffff)/65535.0
		ang := 2 * math.Pi * float64(nd.Community) / float64(comms)
		x[i] = 0.5 + 0.30*math.Cos(ang) + (jx-0.5)*0.18
		y[i] = 0.5 + 0.30*math.Sin(ang) + (jy-0.5)*0.18
	}
	type ed struct{ a, b int }
	var es []ed
	for _, e := range g.Edges {
		a, ok1 := idx[e.From]
		b, ok2 := idx[e.To]
		if ok1 && ok2 && a != b {
			es = append(es, ed{a, b})
		}
	}
	nc := 0
	for _, c := range connected {
		if c {
			nc++
		}
	}
	if nc == 0 {
		nc = 1
	}
	k := 1.6 * math.Sqrt(1.0/float64(nc))    // ideal edge length: loose enough that clusters read as clusters
	cell := 2.5 * math.Sqrt(1.0/float64(nc)) // repulsion neighbourhood
	cols := int(1.0/cell) + 2
	grid := make([][]int, cols*cols)
	iters := 45
	dx, dy := make([]float64, n), make([]float64, n)
	for it := 0; it < iters; it++ {
		t := 0.08 * (1 - float64(it)/float64(iters)) // cooling
		for i := range dx {
			dx[i], dy[i] = 0, 0
		}
		for c := range grid {
			grid[c] = grid[c][:0]
		}
		for i := 0; i < n; i++ {
			if !connected[i] {
				continue
			}
			cx, cy := cellOf(x[i], cell, cols), cellOf(y[i], cell, cols)
			grid[cy*cols+cx] = append(grid[cy*cols+cx], i)
		}
		for i := 0; i < n; i++ {
			if !connected[i] {
				continue
			}
			cx, cy := cellOf(x[i], cell, cols), cellOf(y[i], cell, cols)
			for gy := cy - 1; gy <= cy+1; gy++ {
				for gx := cx - 1; gx <= cx+1; gx++ {
					if gx < 0 || gy < 0 || gx >= cols || gy >= cols {
						continue
					}
					for _, j := range grid[gy*cols+gx] {
						if j <= i {
							continue
						}
						ddx, ddy := x[i]-x[j], y[i]-y[j]
						d2 := ddx*ddx + ddy*ddy
						if d2 < 1e-9 {
							ddx, ddy, d2 = 1e-3*float64(i-j), 1e-3, 1e-6
						}
						d := math.Sqrt(d2)
						f := k * k / d
						dx[i] += ddx / d * f
						dy[i] += ddy / d * f
						dx[j] -= ddx / d * f
						dy[j] -= ddy / d * f
					}
				}
			}
		}
		for _, e := range es {
			ddx, ddy := x[e.a]-x[e.b], y[e.a]-y[e.b]
			d := math.Sqrt(ddx*ddx+ddy*ddy) + 1e-9
			f := d * d / k
			dx[e.a] -= ddx / d * f
			dy[e.a] -= ddy / d * f
			dx[e.b] += ddx / d * f
			dy[e.b] += ddy / d * f
		}
		for i := 0; i < n; i++ {
			if !connected[i] {
				continue
			}
			dx[i] += (0.5 - x[i]) * 0.2 * k // gentle gravity keeps components together
			dy[i] += (0.5 - y[i]) * 0.2 * k
			d := math.Sqrt(dx[i]*dx[i]+dy[i]*dy[i]) + 1e-9
			step := math.Min(d, t)
			x[i] += dx[i] / d * step
			y[i] += dy[i] / d * step
		}
	}
	var xs, ys []float64
	for i := 0; i < n; i++ {
		if connected[i] {
			xs, ys = append(xs, x[i]), append(ys, y[i])
		}
	}
	lo := func(v []float64, q float64) float64 {
		if len(v) == 0 {
			return 0
		}
		s := append([]float64(nil), v...)
		sort.Float64s(s)
		return s[int(q*float64(len(s)-1))]
	}
	minX, maxX, minY, maxY := lo(xs, 0.02), lo(xs, 0.98), lo(ys, 0.02), lo(ys, 0.98)
	sx, sy := math.Max(maxX-minX, 1e-9), math.Max(maxY-minY, 1e-9)
	// outliers beyond the 2nd-98th percentile are compressed smoothly (never overlapped, never squashed flat)
	clamp := func(t float64) float64 {
		s := func(u float64) float64 { return 0.19 * (1 - math.Exp(-2*u)) }
		switch {
		case t < 0:
			return -s(-t)
		case t > 1:
			return 1 + s(t-1)
		}
		return t
	}
	var alone []int
	for i, nd := range g.Nodes {
		if !connected[i] {
			alone = append(alone, i)
			continue
		}
		out[nd.ID] = Pos{0.14 + 0.72*clamp((x[i]-minX)/sx), 0.14 + 0.72*clamp((y[i]-minY)/sy)}
	}
	// files with no connections sit on an outer ring, evenly spaced, so they never distort the map
	sort.Slice(alone, func(a, b int) bool { return g.Nodes[alone[a]].ID < g.Nodes[alone[b]].ID })
	for j, i := range alone {
		ang := 2 * math.Pi * float64(j) / float64(len(alone))
		out[g.Nodes[i].ID] = Pos{0.5 + 0.47*math.Cos(ang), 0.5 + 0.47*math.Sin(ang)}
	}
	return out
}

func cellOf(v, cell float64, cols int) int {
	c := int(math.Max(0, v) / cell)
	if c >= cols {
		c = cols - 1
	}
	return c
}
