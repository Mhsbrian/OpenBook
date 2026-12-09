/*
 * Copyright (C) 2026 The OpenBook Authors
 * SPDX-License-Identifier: Apache-2.0
 */
package dev.openbook.test.chosenicons;

import android.app.PictureInPictureParams;
import android.os.Bundle;

/** Goes into picture-in-picture a second after it starts. */
public class PipActivity extends FixtureActivity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().getDecorView().postDelayed(
                () -> enterPictureInPictureMode(new PictureInPictureParams.Builder().build()), 1000);
    }
}
