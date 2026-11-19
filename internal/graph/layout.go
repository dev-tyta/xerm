package graph

import (
	"hash/fnv"
	"math"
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
	k := math.Sqrt(1.0 / float64(n)) // ideal edge length
	cell := 2.5 * k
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
			cx, cy := cellOf(x[i], cell, cols), cellOf(y[i], cell, cols)
			grid[cy*cols+cx] = append(grid[cy*cols+cx], i)
		}
		for i := 0; i < n; i++ {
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
			dx[i] += (0.5 - x[i]) * 0.2 * k // gentle gravity keeps components together
			dy[i] += (0.5 - y[i]) * 0.2 * k
			d := math.Sqrt(dx[i]*dx[i]+dy[i]*dy[i]) + 1e-9
			step := math.Min(d, t)
			x[i] += dx[i] / d * step
			y[i] += dy[i] / d * step
		}
	}
	minX, maxX, minY, maxY := math.Inf(1), math.Inf(-1), math.Inf(1), math.Inf(-1)
	for i := 0; i < n; i++ {
		minX, maxX = math.Min(minX, x[i]), math.Max(maxX, x[i])
		minY, maxY = math.Min(minY, y[i]), math.Max(maxY, y[i])
	}
	sx, sy := math.Max(maxX-minX, 1e-9), math.Max(maxY-minY, 1e-9)
	for i, nd := range g.Nodes {
		out[nd.ID] = Pos{0.03 + 0.94*(x[i]-minX)/sx, 0.03 + 0.94*(y[i]-minY)/sy}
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
