package com.minitools.scsignature

import org.junit.Assert.assertEquals
import org.junit.Test

/** Owner 25.11: the header is the manufacturer's mark + the model, never the maker twice (as in 0.4.0). */
class HeaderNameTest {
    @Test
    fun modelAloneNextToTheMark() {
        assertEquals("Golem", headerModelName("Golem", "Drake Interplanetary"))          // what the PC sends
        assertEquals("Golem", headerModelName("Drake Golem", "Drake Interplanetary"))
        assertEquals("Hyun", headerModelName("Gatac Hyun", "Gatac Manufacture"))
        assertEquals("Prospector", headerModelName("MISC Prospector", "MISC"))
        assertEquals("MOLE", headerModelName("Argo MOLE", "Argo Astronautics"))
        assertEquals("Aurora MR", headerModelName("Aurora MR", "Roberts Space Industries"))
        assertEquals("Drake", headerModelName("Drake", "Drake Interplanetary"))           // never empty
        assertEquals("Golem", headerModelName("Golem", null))
    }
}
