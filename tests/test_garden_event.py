import json
from pathlib import Path
import pytest
from maalimbus.mirror.event_vision import (choice_options, garden_refusal_choice,
                                    refusal_choice)


def test_a_page_with_its_own_decline_row_is_answerable_without_a_name():
    """Live ``packaged-mirror-20261022-013228`` met an unnamed shoes event and stopped.

    The event's name is not what makes declining safe: the page prints ``Refuse.``.
    """
    size=(1920,1080)
    rows=[{'text':'Choices','box':(1090,190,170,40),'score':.95},
          {'text':'Put on the shoes.','box':(1090,280,610,80),'score':.96},
          {'text':'Refuse.','box':(1090,420,610,80),'score':.96}]
    options=choice_options(rows,size)
    assert [text for _,text in options]==['Put on the shoes.','Refuse.']
    assert refusal_choice(rows,size,options)==1


def test_two_declining_rows_or_none_are_not_guessed():
    size=(1920,1080)
    two=[{'text':'Choices','box':(1090,190,170,40),'score':.95},
         {'text':'Refuse.','box':(1090,280,610,80),'score':.96},
         {'text':'Decline.','box':(1090,420,610,80),'score':.96}]
    assert refusal_choice(two,size,choice_options(two,size)) is None
    none=[{'text':'Choices','box':(1090,190,170,40),'score':.95},
          {'text':'Put on the shoes.','box':(1090,280,610,80),'score':.96},
          {'text':'Keep walking.','box':(1090,420,610,80),'score':.96}]
    assert refusal_choice(none,size,choice_options(none,size)) is None
