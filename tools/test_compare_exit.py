import unittest
from compare_exit import check_exit


def node(index,label,box,parent=-1,click=True):
    x,t,r,b=box
    return {'index':index,'parent':parent,'text':label,'content-desc':'',
            'bounds':f'[{x},{t}][{r},{b}]','enabled':'true','clickable':str(click).lower()}


def layout(top,bottom):
    return [node(0,'',(32,top,748,bottom)),node(1,'结束对比',(320,top+5,460,top+48),0,False),
            node(2,'',(584,1438,780,1574)),node(3,'我的',(652,1510,702,1550),2,False)]


class CompareExit(unittest.TestCase):
    def test_same_size_price_line_left_only_65_pixels(self):
        with self.assertRaises(AssertionError):
            check_exit(layout(1373,1438),320)

    def test_full_parent_cannot_extend_under_navigation(self):
        with self.assertRaises(AssertionError):
            check_exit(layout(1373,1473),320)

    def test_parent_not_text_defines_hotspot(self):
        self.assertEqual(check_exit(layout(1305,1405),320),(32,1305,748,1405))
        self.assertEqual(check_exit(layout(1342,1438),320),(32,1342,748,1438))

    def test_missing_control_or_navigation_never_succeeds(self):
        for rows in ([],layout(1305,1405)[2:],layout(1305,1405)[:2]):
            with self.assertRaises(AssertionError):
                check_exit(rows,320)
