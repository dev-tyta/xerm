import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import latex_render as lr

SRC = r"""\documentclass{article}
\usepackage{amsmath}
\title{On \emph{Small} Things}
\author{Ada Lovelace}
\begin{document}
\maketitle
\begin{abstract}A short abstract.\end{abstract}
\section{Intro}
Some \textbf{bold} and \textit{italic} text with $E=mc^2$ and a footnote\footnote{noted}. 50\% of cases -- see~\cite{k1}.

\begin{equation}
a_1 + b_2 = \sum_{i=1}^n i
\end{equation}
\subsection*{Lists}
\begin{itemize}
\item one
\item two \begin{enumerate}\item inner\end{enumerate}
\end{itemize}
\begin{tabular}{|l|c|}
\hline
A & B \\ \hline
1 & 2 \\ \hline
\end{tabular}
\begin{verbatim}
x < y && z
\end{verbatim}
% a comment that must vanish
\begin{figure}\includegraphics[width=3cm]{missing.png}\caption{A figure}\end{figure}
\newpage
\section{Next}
End <script>alert(1)</script>.
\end{document}"""


class Latex(unittest.TestCase):
    def setUp(self):
        self.body, self.heads, self.math = lr.render_body(SRC)

    def test_structure(self):
        b = self.body
        self.assertIn("<h1>On <em>Small</em> Things</h1>", b)
        self.assertIn("Ada Lovelace", b)
        self.assertIn("<h2 id=\"s1\">Intro</h2>", b)
        self.assertIn("<h3", b)  # starred subsection still a heading
        self.assertEqual([h[1] for h in self.heads][:2], ["Intro", "Lists"])
        self.assertIn("<b>bold</b>", b)
        self.assertIn("<i>italic</i>", b)
        self.assertIn("<hr class=pagebreak>", b)
        self.assertIn("class=abstract", b)

    def test_lists_tables_verbatim_figures(self):
        b = self.body
        self.assertEqual(b.count("<ul>"), 1)
        self.assertIn("<ol><li>inner</li></ol>", b)
        self.assertIn("<td>A</td><td>B</td>", b)
        self.assertIn("<pre>x &lt; y &amp;&amp; z</pre>", b)
        self.assertIn("[figure: missing.png]", b)
        self.assertIn("<figcaption>A figure</figcaption>", b)
        self.assertNotIn("comment that must vanish", b)

    def test_math_is_kept_for_the_renderer_and_text_is_clean(self):
        b = self.body
        self.assertTrue(self.math)
        self.assertIn("\\(E=mc^2\\)", b)
        self.assertIn("\\begin{equation}", b)
        self.assertIn("a_1 + b_2", b)
        self.assertIn("50% of cases – see [k1]", b)

    def test_no_script_gets_through(self):
        self.assertNotIn("<script>alert", self.body)
        self.assertIn("&lt;script&gt;", self.body)

    def test_page_draws_math_only_with_the_renderer(self):
        self.assertIn("MathJax", lr.render_page(SRC, None, os.path.abspath(__file__)))
        self.assertIn("downloaded", lr.render_page(SRC, None, None))


if __name__ == "__main__":
    unittest.main()


class Links(unittest.TestCase):
    def test_only_web_and_mail_links_and_the_address_cannot_break_out(self):
        b, _h, _m = lr.render_body(r'\begin{document}\href{javascript:alert(1)}{click} \href{https://a.b/c" onmouseover="x}{ok} \url{mailto:a@b.c}\end{document}')
        self.assertNotIn("javascript", b.replace("click", ""))
        self.assertIn("click", b)
        self.assertNotIn('" onmouseover="', b)
        self.assertIn("&quot; onmouseover=&quot;", b)
        self.assertIn('href="mailto:a@b.c"', b)
