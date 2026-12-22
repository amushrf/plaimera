import unittest

from plaimera.knowledge import csource

SRC = '''#include "x.h"
#define LIMIT 3   /* a "quoted" word */
static const unsigned char name[] = { 'A', 'B' };
static int helper(int a, int b)
{
  return add(a,
             b) + LIMIT;
}

void entry(void)
{
  if (helper(1, 2) > 0) {
    register_cb(1u << TASK_ID, 0, helper);
  }
}
typedef struct { unsigned short conn; unsigned char len; unsigned short off; unsigned char data[1]; } ev_t;
'''


class ScannerTest(unittest.TestCase):
    def test_strip_preserves_offsets(self):
        s = csource.strip(SRC)
        self.assertEqual(len(s), len(SRC))
        self.assertNotIn("quoted", s)
        self.assertNotIn("#define", s)

    def test_functions_and_calls(self):
        fns = {f.name: f for f in csource.functions(SRC)}
        self.assertEqual(set(fns), {"helper", "entry"})
        self.assertTrue(fns["helper"].static)
        add = fns["helper"].calls[0]
        self.assertEqual((add.callee, add.line, add.end_line), ("add", 6, 7))
        reg = [c for c in fns["entry"].calls if c.callee == "register_cb"][0]
        self.assertEqual(reg.args, ("1u << TASK_ID", "0", "helper"))

    def test_struct_fields(self):
        line = SRC.splitlines().index([l for l in SRC.splitlines() if "ev_t;" in l][0]) + 1
        self.assertEqual(csource.struct_fields(SRC, line), ["conn", "len", "off", "data"])

    def test_rename_detection(self):
        self.assertTrue(csource.is_rename("int a = b; f(a);", "int c = b; f(c);"))
        self.assertFalse(csource.is_rename("int a = b; f(a);", "int a = b; f(b);"))
        self.assertFalse(csource.is_rename("x = 1;", "x = 2;"))

    def test_enclosing_declaration(self):
        i = SRC.index("'A'")
        self.assertEqual(csource.enclosing_declaration(SRC, i), "name")
        self.assertEqual(csource.enclosing_declaration(SRC, SRC.index("LIMIT 3")), "LIMIT")

    def test_declared_functions(self):
        names = csource.declared_functions("int f(int a);\nvoid g( void );\nint x = h(3);\n")
        self.assertEqual(names, {"f", "g"})


class IndirectCallsTest(unittest.TestCase):
    def test_function_pointer_call_is_unresolved(self):
        f=csource.functions("void irq(void) { (*callback)(); }")[0]
        self.assertIn("<indirect:callback>",[c.callee for c in f.calls])

if __name__ == "__main__":
    unittest.main()
