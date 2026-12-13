/*
 * Copyright (C) 2026 The OpenBook Authors
 * SPDX-License-Identifier: Apache-2.0
 */
package dev.openbook.test.chosenicons;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.admin.DevicePolicyManager;
import android.content.ComponentName;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;

/**
 * The app's main launcher activity. With the extra {@code notify} it posts a notification, with
 * {@code share} it opens the share sheet, and with {@code ask} it asks for the notification
 * permission (the permission dialog). With {@code uninstall} or {@code admin} it asks for its own
 * uninstall or device-admin activation, as an app does, and closes, so only those screens show.
 */
public class MainActivity extends FixtureActivity {
    static final String CHANNEL = "fixture";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (getIntent().getBooleanExtra("notify", false)) {
            NotificationManager nm = getSystemService(NotificationManager.class);
            nm.createNotificationChannel(
                    new NotificationChannel(CHANNEL, "Fixture", NotificationManager.IMPORTANCE_DEFAULT));
            nm.notify(1, new Notification.Builder(this, CHANNEL)
                    .setSmallIcon(android.R.drawable.ic_dialog_info)
                    .setContentTitle("Icon Fixture")
                    .setContentText("A notification row shows the app's icon")
                    .build());
        }
        if (getIntent().getBooleanExtra("share", false)) {
            Intent send = new Intent(Intent.ACTION_SEND).setType("text/plain")
                    .putExtra(Intent.EXTRA_TEXT, "Icon Fixture");
            startActivity(Intent.createChooser(send, null));
        }
        if (getIntent().getBooleanExtra("ask", false)) {
            requestPermissions(new String[] {android.Manifest.permission.POST_NOTIFICATIONS}, 1);
        }
        if (getIntent().getBooleanExtra("uninstall", false)) {
            startActivity(new Intent(Intent.ACTION_DELETE, Uri.parse("package:" + getPackageName())));
            finish();
        }
        if (getIntent().getBooleanExtra("admin", false)) {
            startActivity(new Intent(DevicePolicyManager.ACTION_ADD_DEVICE_ADMIN).putExtra(
                    DevicePolicyManager.EXTRA_DEVICE_ADMIN, new ComponentName(this, AdminReceiver.class)));
            finish();
        }
    }
}
