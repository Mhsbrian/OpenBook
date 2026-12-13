/*
 * Copyright (C) 2026 The OpenBook Authors
 * SPDX-License-Identifier: Apache-2.0
 */
package dev.openbook.test.chosenicons;

import android.app.Activity;
import android.graphics.Color;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.Gravity;
import android.widget.TextView;

/**
 * An activity that shows its own name. With the extra {@code slow} (milliseconds) it holds its
 * first frame back, so the splash screen stays up long enough for a screenshot.
 */
public class FixtureActivity extends Activity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        long slow = getIntent().getLongExtra("slow", 0);
        if (slow > 0 && slow <= 10_000) SystemClock.sleep(slow);
        TextView text = new TextView(this);
        text.setText(getClass().getSimpleName());
        text.setTextSize(28);
        text.setTextColor(Color.BLACK);
        text.setGravity(Gravity.CENTER);
        setContentView(text);
    }
}
