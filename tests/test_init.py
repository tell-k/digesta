def test_package_is_importable():
    # act
    import digestlib

    # assert
    assert digestlib.__name__ == "digestlib"
