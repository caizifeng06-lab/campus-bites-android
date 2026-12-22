"""Validate the complete exit target in the portrait phone comparison journeys."""
from layout_journey import button


def check_exit(nodes,dpi):
    target=button(nodes,'结束对比')
    nav=button(nodes,'我的')
    assert target and nav, 'missing comparison action or bottom navigation'
    x,y,r,b=target
    assert 0<=y<b<=nav[1] and 0<=x<r and min(r-x,b-y)>=48*dpi/160-1, (
        'comparison exit is clipped or partly covered',target,nav)
    return target
